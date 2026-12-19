/*
 * smp_mat_clean.c - portable 1000x1000 two-thread block linear solver.
 *
 * Linux:
 *     cc -O2 -pthread smp_mat_clean.c -o smp_mat_clean
 *     ./smp_mat_clean
 *
 * UnixLite (RP2350 ARM root or RISC-V root):
 *     built as smp-mat-clean-arm.elf / smp-mat-clean-riscv.elf.
 *     On a guest core (no thread_create) it automatically runs both row-block
 *     halves in one thread.
 *
 * Matrix: N = 1000, B = 40 (25 x 25 blocks), stored in 50 x 50 tiles of
 * 20 x 20 floats (one tile per 4 KB page, 10 MB total) in anonymous mmap
 * memory.  On UnixLite that mapping is the process's VRAM window and is
 * paged through SD swap; on Linux it is ordinary memory.  b and x each use
 * one page.
 *
 * The system is strictly diagonally dominant.  Elimination factors the
 * diagonal block A_kk^T, computes M_i = A_ik * A_kk^-1 and updates
 * A_ij -= M_i * A_kj, alternating row blocks between the two threads.
 */

#define _GNU_SOURCE
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __linux__
#include <pthread.h>
#include <sched.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#else
#include "unix.h"
#endif

#include "mat_common.h"

#ifndef __linux__
UNIX_APP_NEEDS (.stack = 8192, .heap = 512, .thread_stack = 8192);
#endif

#define N 1000
#define B 40
#define T 20
#define BT (B / T)              /* 2 tiles per block side */
#define NB (N / B)              /* 25 blocks */
#define NT (N / T)              /* 50 tiles per row */
#define TILE_PAGES (NT * NT)    /* 2500 pages */
#define PAGE_BYTES 4096u

typedef float tile_t[T][T];

/* -------------------------------------------------------------------------
 * Platform layer: threads, barrier, paged memory, stop/timing.
 * ------------------------------------------------------------------------- */

#ifdef __linux__

struct thread_handle
{
  pthread_t       thread;
  int (*fn) (void*);
  void* arg;
  int   rc;
};

static void*
linux_thread_entry (void* p)
{
  struct thread_handle* h = (struct thread_handle*)p;
  h->rc                   = h->fn (h->arg);
  return NULL;
}

static bool
thread_start (struct thread_handle* h, int (*fn) (void*), void* arg)
{
  h->fn  = fn;
  h->arg = arg;
  h->rc  = 0;
  return pthread_create (&h->thread, NULL, linux_thread_entry, h) == 0;
}

static int
thread_join (struct thread_handle* h)
{
  (void)pthread_join (h->thread, NULL);
  return h->rc;
}

static pthread_barrier_t g_barrier;

static bool
barrier_init (void)
{
  return pthread_barrier_init (&g_barrier, NULL, 2u) == 0;
}

static void
barrier_finish (void)
{
  pthread_barrier_destroy (&g_barrier);
}

static void
barrier_wait (void)
{
  (void)pthread_barrier_wait (&g_barrier);
}

#define MMAP_FLAGS (MAP_PRIVATE | MAP_ANONYMOUS)

static inline void
page_read (const void* va, void* dst, size_t len)
{
  memcpy (dst, va, len);
}

static inline void
page_write (void* va, const void* src, size_t len)
{
  memcpy (va, src, len);
}

static inline bool
should_stop (void)
{
  return false;
}

static inline bool
stop_requested (void)
{
  return false;
}

static inline void
request_stop (void)
{
}

static uint32_t
now_ticks (void)
{
  struct timespec ts;
  (void)clock_gettime (CLOCK_MONOTONIC, &ts);
  return (uint32_t)((uint64_t)ts.tv_sec * 1000000u + (uint64_t)ts.tv_nsec / 1000u);
}

#else /* UnixLite */

struct thread_handle
{
  int tid;
};

static bool
thread_start (struct thread_handle* h, int (*fn) (void*), void* arg)
{
  h->tid = sys_thread_create (fn, arg);
  return h->tid >= 0;
}

static int
thread_join (struct thread_handle* h)
{
  return sys_thread_join (h->tid);
}

/* Barrier words in the final VRAM page: [0] count, [1] generation,
 * [2] stop flag.  sys_atomic_add() on VRAM is serialized across both cores
 * by the OS SIO spinlock 31. */
static volatile uint32_t* g_bar;

static bool
barrier_init (void)
{
  g_bar[0] = 0u;
  g_bar[1] = 0u;
  g_bar[2] = 0u;
  __atomic_thread_fence (__ATOMIC_SEQ_CST);
  return true;
}

static void
barrier_finish (void)
{
}

static void
barrier_wait (void)
{
  __atomic_thread_fence (__ATOMIC_SEQ_CST);
  uint32_t gen = sys_atomic_add (&g_bar[1], 0u);
  uint32_t old = sys_atomic_add (&g_bar[0], 1u);
  if (old == 1u)
    {
      (void)sys_atomic_add (&g_bar[0], (uint32_t)-2);
      (void)sys_atomic_add (&g_bar[1], 1u);
    }
  else
    {
      unsigned spins = 0u;
      while (sys_atomic_add (&g_bar[1], 0u) == gen)
        {
          if (++spins < 64u)
            sched_yield ();
          else
            usleep (1000u);
        }
    }
  __atomic_thread_fence (__ATOMIC_SEQ_CST);
}

#define MMAP_FLAGS MAP_ANONYMOUS

static inline void
page_read (const void* va, void* dst, size_t len)
{
  (void)sys_vread (va, dst, (uint32_t)len);
}

static inline void
page_write (void* va, const void* src, size_t len)
{
  (void)sys_vwrite (va, src, (uint32_t)len);
}

static inline bool
should_stop (void)
{
  return sys_should_stop () != 0;
}

static inline bool
stop_requested (void)
{
  return sys_atomic_add (&g_bar[2], 0u) != 0u;
}

static inline void
request_stop (void)
{
  (void)sys_atomic_add (&g_bar[2], 1u);
}

static uint32_t
now_ticks (void)
{
  return sys_cycles ();
}

#endif

/* -------------------------------------------------------------------------
 * Paged matrix access (same page layout on Linux and UnixLite).
 * ------------------------------------------------------------------------- */

static uint8_t* g_base;

static uint8_t*
b_page (void)
{
  return g_base + (size_t)TILE_PAGES * PAGE_BYTES;
}

static uint8_t*
x_page (void)
{
  return b_page () + PAGE_BYTES;
}

static uint8_t*
bar_page (void)
{
  return x_page () + PAGE_BYTES;
}

static size_t
map_bytes (void)
{
  return (size_t)(TILE_PAGES + 3u) * PAGE_BYTES;
}

static uint8_t*
tile_va (int tr, int tc)
{
  return g_base + (size_t)(tr * NT + tc) * PAGE_BYTES;
}

/* -------------------------------------------------------------------------
 * Solver.
 * ------------------------------------------------------------------------- */

static float LU[B][B];
static int   pivot[B];

static void
lu_decompose_inplace (float a[B][B], int piv[B])
{
  for (int i = 0; i < B; ++i)
    piv[i] = i;
  for (int i = 0; i < B; ++i)
    {
      float max_val = 0.0f;
      int   max_row = i;
      for (int r = i; r < B; ++r)
        {
          float v = mat_fabs (a[r][i]);
          if (v > max_val)
            {
              max_val = v;
              max_row = r;
            }
        }
      if (max_row != i)
        {
          int tv = piv[i];
          piv[i] = piv[max_row];
          piv[max_row] = tv;
          for (int c = 0; c < B; ++c)
            {
              float f = a[i][c];
              a[i][c] = a[max_row][c];
              a[max_row][c] = f;
            }
        }
      for (int r = i + 1; r < B; ++r)
        {
          float factor = a[r][i] / a[i][i];
          a[r][i] = factor;
          for (int c = i + 1; c < B; ++c)
            a[r][c] = a[r][c] - factor * a[i][c];
        }
    }
}

static void
lu_solve_inplace (const float lu[B][B], const int piv[B], float x[B])
{
  float t[B];
  for (int i = 0; i < B; ++i)
    {
      t[i] = x[piv[i]];
      for (int j = 0; j < i; ++j)
        t[i] = t[i] - lu[i][j] * t[j];
    }
  for (int i = B - 1; i >= 0; --i)
    {
      float v = t[i];
      for (int j = i + 1; j < B; ++j)
        v = v - lu[i][j] * x[j];
      x[i] = v / lu[i][i];
    }
}

static void
build_system (void)
{
  tile_t C;
  for (int br = 0; br < NT; ++br)
    {
      float rsum[T];
      float bi[T];
      for (int r = 0; r < T; ++r)
        {
          rsum[r] = 0.0f;
          bi[r]   = 0.0f;
        }
      for (int bc = 0; bc < NT; ++bc)
        {
          if (bc == br)
            continue;
          for (int r = 0; r < T; ++r)
            for (int c = 0; c < T; ++c)
              {
                float v = mat_offdiag ((uint32_t)(br * T + r),
                                       (uint32_t)(bc * T + c));
                C[r][c] = v;
                rsum[r] = rsum[r] + mat_fabs (v);
                bi[r]   = bi[r] + v * mat_xtrue ((uint32_t)(bc * T + c));
              }
          page_write (tile_va (br, bc), C, sizeof (C));
        }
      for (int r = 0; r < T; ++r)
        {
          for (int c = 0; c < T; ++c)
            {
              if (r == c)
                continue;
              float v = mat_offdiag ((uint32_t)(br * T + r),
                                     (uint32_t)(br * T + c));
              C[r][c] = v;
              rsum[r] = rsum[r] + mat_fabs (v);
              bi[r]   = bi[r] + v * mat_xtrue ((uint32_t)(br * T + c));
            }
          float d = rsum[r] + 5.0f;
          C[r][r] = d;
          bi[r]   = bi[r] + d * mat_xtrue ((uint32_t)(br * T + r));
        }
      page_write (tile_va (br, br), C, sizeof (C));
      page_write (b_page () + (size_t)br * T * sizeof (float), bi, sizeof (bi));
      if ((br % 10) == 9)
        printf ("[SMP-MAT] build rows %d / %d\n", (br + 1) * T, N);
    }
}

static void
load_diag_block_T (int k)
{
  tile_t C;
  for (int tr = 0; tr < BT; ++tr)
    for (int tc = 0; tc < BT; ++tc)
      {
        page_read (tile_va (k * BT + tr, k * BT + tc), C, sizeof (C));
        for (int r = 0; r < T; ++r)
          for (int c = 0; c < T; ++c)
            LU[tc * T + c][tr * T + r] = C[r][c]; /* A_kk^T */
      }
}

static void
load_diag_block (int k)
{
  tile_t C;
  for (int tr = 0; tr < BT; ++tr)
    for (int tc = 0; tc < BT; ++tc)
      {
        page_read (tile_va (k * BT + tr, k * BT + tc), C, sizeof (C));
        for (int r = 0; r < T; ++r)
          for (int c = 0; c < T; ++c)
            LU[tr * T + r][tc * T + c] = C[r][c];
      }
}

/* Compute M_i = A_ik * A_kk^-1 into the dead A_ik tiles, update b_i, and
 * update A_ij -= M_i * A_kj for j = k+1..NB-1. */
static void
process_row_block (int k, int i, bool* stop)
{
  tile_t C, M, K;
  float  bk[B];
  float  bi[B];
  float  row[B];

  page_read (b_page () + (size_t)k * B * sizeof (float), bk, sizeof (bk));
  page_read (b_page () + (size_t)i * B * sizeof (float), bi, sizeof (bi));

  for (int r = 0; r < B; ++r)
    {
      const int gr = i * BT + r / T;
      const int lr = r % T;
      for (int tc = 0; tc < BT; ++tc)
        page_read (tile_va (gr, k * BT + tc) + (size_t)lr * T * sizeof (float),
                   &row[tc * T], T * sizeof (float));

      lu_solve_inplace (LU, pivot, row);

      float s = 0.0f;
      for (int c = 0; c < B; ++c)
        s = s + row[c] * bk[c];
      bi[r] = bi[r] - s;

      for (int tc = 0; tc < BT; ++tc)
        page_write (tile_va (gr, k * BT + tc) + (size_t)lr * T * sizeof (float),
                    &row[tc * T], T * sizeof (float));

      if ((r & 7) == 7 && should_stop ())
        {
          request_stop ();
          *stop = true;
          break;
        }
    }
  page_write (b_page () + (size_t)i * B * sizeof (float), bi, sizeof (bi));

  for (int j = k + 1; j < NB && !*stop; ++j)
    {
      for (int tr = 0; tr < BT && !*stop; ++tr)
        {
          for (int tc = 0; tc < BT; ++tc)
            {
              page_read (tile_va (i * BT + tr, j * BT + tc), C, sizeof (C));
              for (int kt = 0; kt < BT; ++kt)
                {
                  page_read (tile_va (i * BT + tr, k * BT + kt), M, sizeof (M));
                  page_read (tile_va (k * BT + kt, j * BT + tc), K, sizeof (K));
                  for (int rr = 0; rr < T; ++rr)
                    for (int cc = 0; cc < T; ++cc)
                      {
                        float sum = 0.0f;
                        for (int kk = 0; kk < T; ++kk)
                          sum = sum + M[rr][kk] * K[kk][cc];
                        C[rr][cc] = C[rr][cc] - sum;
                      }
                }
              page_write (tile_va (i * BT + tr, j * BT + tc), C, sizeof (C));
              if (should_stop ())
                {
                  request_stop ();
                  *stop = true;
                  break;
                }
            }
        }
      sched_yield ();
    }
}

static void
back_substitute (void)
{
  tile_t C;
  float  rhs[B];
  float  xj[B];

  for (int ib = NB - 1; ib >= 0; --ib)
    {
      if (should_stop ())
        {
          request_stop ();
          return;
        }
      page_read (b_page () + (size_t)ib * B * sizeof (float), rhs, sizeof (rhs));
      for (int jb = ib + 1; jb < NB; ++jb)
        {
          page_read (x_page () + (size_t)jb * B * sizeof (float), xj, sizeof (xj));
          for (int tr = 0; tr < BT; ++tr)
            for (int tc = 0; tc < BT; ++tc)
              {
                page_read (tile_va (ib * BT + tr, jb * BT + tc), C, sizeof (C));
                for (int r = 0; r < T; ++r)
                  {
                    float s = 0.0f;
                    for (int c = 0; c < T; ++c)
                      s = s + C[r][c] * xj[tc * T + c];
                    rhs[tr * T + r] = rhs[tr * T + r] - s;
                  }
              }
        }
      load_diag_block (ib);
      lu_decompose_inplace (LU, pivot);
      lu_solve_inplace (LU, pivot, rhs);
      page_write (x_page () + (size_t)ib * B * sizeof (float), rhs, sizeof (rhs));
    }
}

static volatile int g_cpu_main   = -1;
static volatile int g_cpu_worker = -1;

static void
solver_run (int id, bool single)
{
  if (id == 0)
    g_cpu_main = sched_getcpu ();
  else
    g_cpu_worker = sched_getcpu ();

  bool stop = false;
  for (int k = 0; k < NB - 1; ++k)
    {
      if (id == 0)
        {
          load_diag_block_T (k);
          lu_decompose_inplace (LU, pivot);
        }
      if (should_stop ())
        request_stop ();
      if (!single)
        {
          barrier_wait ();
          if (stop_requested ())
            {
              stop = true;
              break;
            }
        }
      else if (stop_requested ())
        {
          stop = true;
          break;
        }

      for (int i = k + 1; i < NB; ++i)
        if (single || (((i - (k + 1)) & 1) == id))
          {
            bool work_stop = false;
            process_row_block (k, i, &work_stop);
            if (single && id == 0 && !work_stop)
              printf ("[SMP-MAT] eliminate block %d / %d row %d / %d\n",
                      k + 1, NB - 1, i - k, NB - 1 - k);
            if (work_stop)
              {
                stop = true;
                break;
              }
          }

      if (should_stop ())
        request_stop ();
      if (!single)
        barrier_wait ();
      if (stop_requested ())
        {
          stop = true;
          break;
        }
      if (id == 0)
        printf ("[SMP-MAT] eliminate block %d / %d\n", k + 1, NB - 1);
    }

  if (id == 0 && !stop)
    back_substitute ();
}

static int
worker_main (void* arg)
{
  (void)arg;
  solver_run (1, false);
  return 0;
}

int
main (int argc, char** argv)
{
  g_cpu_main   = -1;
  g_cpu_worker = -1;
  g_base       = (uint8_t*)mmap (NULL, map_bytes (), PROT_READ | PROT_WRITE,
                                 MMAP_FLAGS, -1, 0);
  if (g_base == MAP_FAILED)
    {
      printf ("[SMP-MAT] mmap failed\n");
      return 1;
    }
#ifndef __linux__
  g_bar = (volatile uint32_t*)bar_page ();
#endif
  if (!barrier_init ())
    {
      printf ("[SMP-MAT] barrier init failed\n");
      return 1;
    }

  printf ("[SMP-MAT] 1000x1000 block solver: N=%d B=%d blocks=%d\n", N, B, NB);
  build_system ();
  if (should_stop ())
    {
      barrier_finish ();
      munmap (g_base, map_bytes ());
      return 3;
    }

  uint32_t           t0 = now_ticks ();
  struct thread_handle worker;
  bool                 two = thread_start (&worker, worker_main, NULL);
  if (two)
    {
      printf ("[SMP-MAT] two threads (main + worker)\n");
      solver_run (0, false);
      int wrc = thread_join (&worker);
      if (wrc != 0)
        {
          printf ("[SMP-MAT] worker returned %d\n", wrc);
          barrier_finish ();
          munmap (g_base, map_bytes ());
          return 1;
        }
    }
  else
    {
      printf ("[SMP-MAT] no worker thread: single-thread mode\n");
      solver_run (0, true);
    }
  uint32_t elapsed = now_ticks () - t0;
  if (stop_requested ())
    {
      printf ("[SMP-MAT] stopped\n");
      barrier_finish ();
      munmap (g_base, map_bytes ());
      return 3;
    }

  float maxe = 0.0f;
  float x0   = 0.0f;
  float xb[B];
  bool  ok = true;
  for (int b = 0; b < NB; ++b)
    {
      page_read (x_page () + (size_t)b * B * sizeof (float), xb, sizeof (xb));
      if (b == 0)
        x0 = xb[0];
      for (int r = 0; r < B; ++r)
        {
          float e = mat_fabs (xb[r] - mat_xtrue ((uint32_t)(b * B + r)));
          if (e > maxe)
            maxe = e;
          if (!(xb[r] == xb[r]))
            ok = false;
        }
    }
  ok = ok && (maxe < 1e-3f);

  if (g_cpu_worker >= 0)
    printf ("[SMP-MAT] cpus: main=%d worker=%d elapsed ticks=%lu\n", g_cpu_main,
            g_cpu_worker, (unsigned long)elapsed);
  else
    printf ("[SMP-MAT] cpus: main=%d single-thread elapsed ticks=%lu\n", g_cpu_main,
            (unsigned long)elapsed);

  printf ("[SMP-MAT] done: x[0]=%f max|x-x_true|=%f  %s\n", (double)x0,
          (double)maxe, ok ? "PASS" : "FAIL");
  printf ("%s: %d check(s) failed\n",
          (argc > 0 && argv && argv[0]) ? argv[0] : "smp-mat-clean",
          ok ? 0 : 1);

  barrier_finish ();
  munmap (g_base, map_bytes ());
  return ok ? 0 : 2;
}
