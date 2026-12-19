/*
 * smp_mat_core.h - /smp-mat-arm.elf and /smp-mat-riscv.elf:
 *                  two-thread 1000x1000 block linear solver (B = 40).
 *
 * Port of the upstream Pico 2 `smp-mat-test` parallel block elimination to
 * the dynamic .ELF app model (libunix + sys_thread_create), with the full
 * 1000x1000 system (10 x 10 blocks of 100 x 100) and the matrix in the
 * process's VRAM window (paged to SD swap on Pico 2 without PSRAM).
 *
 * Storage: the matrix is kept in 50x50 tiles of 20x20 floats, one tile per
 * 4 KB virtual page (10 MB total); b and x are each in one page.  A single
 * 40x40 LU block lives in SRAM, shared by both threads:
 *   - the main thread factors the diagonal block A_kk^T, then both threads
 *     compute M_i = A_ik * A_kk^-1 row by row, overwriting the dead A_ik
 *     tiles, and update A_ij -= M_i * A_kj (assigned row blocks alternate
 *     between the two threads);
 *   - the matrix is diagonally dominant, so pivoting stays inside the
 *     40x40 diagonal block;
 *   - if sys_thread_create() is unavailable (a guest app on Core 1), the
 *     same solver falls back to single-thread mode on that core;
 *   - barriers use a private VRAM page through sys_atomic_add(), which is
 *     cross-core safe via the OS SIO spinlock 31.
 */

#include "unix.h"
#include "mat_common.h"
#include <stdbool.h>

UNIX_APP_NEEDS (.stack = 8192, .heap = 512, .thread_stack = 8192);

#define SMP_N 1000
#define SMP_B 40
#define SMP_T 20
#define SMP_BT (SMP_B / SMP_T) /* 2 tiles per block side */
#define SMP_NB (SMP_N / SMP_B) /* 25 blocks */
#define SMP_NT (SMP_N / SMP_T) /* 50 tiles per row */
#define SMP_TILE_PAGES (SMP_NT * SMP_NT) /* 2500 pages */
#define PAGE_BYTES 4096u

typedef float tile_t[SMP_T][SMP_T];

/* Shared 100x100 diagonal block, factored as A_kk^T during elimination. */
static float LU[SMP_B][SMP_B];
static int   pivot[SMP_B];

/* Barrier / control words in the last VRAM page: [0] count, [1] gen,
 * [2] stop requested. Accessed only with sys_atomic_add(). */
static volatile uint32_t* g_bar;
static volatile int       g_cpu_main;
static volatile int       g_cpu_worker;

static uint8_t* g_base;
static uint8_t* b_page (void) { return g_base + (size_t)SMP_TILE_PAGES * PAGE_BYTES; }
static uint8_t* x_page (void) { return b_page () + PAGE_BYTES; }
static uint8_t* bar_page (void) { return x_page () + PAGE_BYTES; }
static size_t   map_bytes (void) { return (size_t)(SMP_TILE_PAGES + 3u) * PAGE_BYTES; }

static uint8_t*
tile_va (int tr, int tc)
{
  return g_base + ((size_t)(tr * SMP_NT + tc) * PAGE_BYTES);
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

static bool
stop_requested (void)
{
  return sys_atomic_add (&g_bar[2], 0u) != 0u;
}

static void
lu_decompose_inplace (float a[SMP_B][SMP_B], int piv[SMP_B])
{
  for (int i = 0; i < SMP_B; ++i)
    piv[i] = i;
  for (int i = 0; i < SMP_B; ++i)
    {
      float max_val = 0.0f;
      int   max_row = i;
      for (int r = i; r < SMP_B; ++r)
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
          for (int c = 0; c < SMP_B; ++c)
            {
              float f = a[i][c];
              a[i][c] = a[max_row][c];
              a[max_row][c] = f;
            }
        }
      for (int r = i + 1; r < SMP_B; ++r)
        {
          float factor = a[r][i] / a[i][i];
          a[r][i] = factor;
          for (int c = i + 1; c < SMP_B; ++c)
            a[r][c] = a[r][c] - factor * a[i][c];
        }
    }
}

static void
lu_solve_inplace (const float lu[SMP_B][SMP_B], const int piv[SMP_B],
                  float x[SMP_B])
{
  float t[SMP_B];
  for (int i = 0; i < SMP_B; ++i)
    {
      t[i] = x[piv[i]];
      for (int j = 0; j < i; ++j)
        t[i] = t[i] - lu[i][j] * t[j];
    }
  for (int i = SMP_B - 1; i >= 0; --i)
    {
      float v = t[i];
      for (int j = i + 1; j < SMP_B; ++j)
        v = v - lu[i][j] * x[j];
      x[i] = v / lu[i][i];
    }
}

__attribute__ ((noinline)) static void
build_system (void)
{
  tile_t C;
  for (int br = 0; br < SMP_NT; ++br)
    {
      float rsum[SMP_T];
      float bi[SMP_T];
      for (int r = 0; r < SMP_T; ++r)
        {
          rsum[r] = 0.0f;
          bi[r]   = 0.0f;
        }
      for (int bc = 0; bc < SMP_NT; ++bc)
        {
          if (bc == br)
            continue;
          for (int r = 0; r < SMP_T; ++r)
            for (int c = 0; c < SMP_T; ++c)
              {
                float v = mat_offdiag ((uint32_t)(br * SMP_T + r),
                                       (uint32_t)(bc * SMP_T + c));
                C[r][c] = v;
                rsum[r] = rsum[r] + mat_fabs (v);
                bi[r]   = bi[r] + v * mat_xtrue ((uint32_t)(br * SMP_T + c));
              }
          sys_vwrite (tile_va (br, bc), C, sizeof (tile_t));
          sched_yield ();
        }
      for (int r = 0; r < SMP_T; ++r)
        {
          for (int c = 0; c < SMP_T; ++c)
            {
              if (r == c)
                continue;
              float v = mat_offdiag ((uint32_t)(br * SMP_T + r),
                                     (uint32_t)(br * SMP_T + c));
              C[r][c] = v;
              rsum[r] = rsum[r] + mat_fabs (v);
              bi[r]   = bi[r] + v * mat_xtrue ((uint32_t)(br * SMP_T + c));
            }
          float d = rsum[r] + 5.0f;
          C[r][r] = d;
          bi[r]   = bi[r] + d * mat_xtrue ((uint32_t)(br * SMP_T + r));
        }
      sys_vwrite (tile_va (br, br), C, sizeof (tile_t));
      sys_vwrite (b_page () + (size_t)br * SMP_T * sizeof (float), bi, sizeof (bi));
      if ((br % 10) == 9)
        printf ("[SMP-MAT] build rows %d / %d\n", (br + 1) * SMP_T, SMP_N);
      if (sys_should_stop ())
        return;
    }
}

static void
load_diag_block_T (int k)
{
  tile_t C;
  for (int tr = 0; tr < SMP_BT; ++tr)
    for (int tc = 0; tc < SMP_BT; ++tc)
      {
        sys_vread (tile_va (k * SMP_BT + tr, k * SMP_BT + tc), C, sizeof (C));
        for (int r = 0; r < SMP_T; ++r)
          for (int c = 0; c < SMP_T; ++c)
            LU[tc * SMP_T + c][tr * SMP_T + r] = C[r][c]; /* A_kk^T */
      }
}

static void
load_diag_block_normal (int k)
{
  tile_t C;
  for (int tr = 0; tr < SMP_BT; ++tr)
    for (int tc = 0; tc < SMP_BT; ++tc)
      {
        sys_vread (tile_va (k * SMP_BT + tr, k * SMP_BT + tc), C, sizeof (C));
        for (int r = 0; r < SMP_T; ++r)
          for (int c = 0; c < SMP_T; ++c)
            LU[tr * SMP_T + r][tc * SMP_T + c] = C[r][c];
      }
}

/* Compute M_i = A_ik * A_kk^-1 row by row into the A_ik tiles, update b_i,
 * then do all A_ij -= M_i * A_kj updates for j = k+1..NB-1. */
static void
process_row_block (int k, int i, int id, bool* stop)
{
  tile_t C, M, K;
  float  bk[SMP_B];
  float  bi[SMP_B];
  float  row[SMP_B];

  sys_vread (b_page () + (size_t)k * SMP_B * sizeof (float), bk, sizeof (bk));
  sys_vread (b_page () + (size_t)i * SMP_B * sizeof (float), bi, sizeof (bi));

  for (int r = 0; r < SMP_B; ++r)
    {
      const int gr = i * SMP_BT + r / SMP_T;
      const int lr = r % SMP_T;
      for (int tc = 0; tc < SMP_BT; ++tc)
        {
          sys_vread (tile_va (gr, k * SMP_BT + tc) + (size_t)lr * SMP_T * sizeof (float),
                     &row[tc * SMP_T], SMP_T * sizeof (float));
        }
      lu_solve_inplace (LU, pivot, row);
      float s = 0.0f;
      for (int c = 0; c < SMP_B; ++c)
        s = s + row[c] * bk[c];
      bi[r] = bi[r] - s;
      for (int tc = 0; tc < SMP_BT; ++tc)
        {
          sys_vwrite (tile_va (gr, k * SMP_BT + tc) + (size_t)lr * SMP_T * sizeof (float),
                      &row[tc * SMP_T], SMP_T * sizeof (float));
        }
      if ((r & 7) == 7)
        {
          if (sys_should_stop ())
            {
              (void)sys_atomic_add (&g_bar[2], 1u);
              *stop = true;
              break;
            }
        }
    }
  sys_vwrite (b_page () + (size_t)i * SMP_B * sizeof (float), bi, sizeof (bi));

  for (int j = k + 1; j < SMP_NB && !*stop; ++j)
    {
      for (int tr = 0; tr < SMP_BT && !*stop; ++tr)
        {
          for (int tc = 0; tc < SMP_BT; ++tc)
            {
              sys_vread (tile_va (i * SMP_BT + tr, j * SMP_BT + tc), C, sizeof (C));
              for (int kt = 0; kt < SMP_BT; ++kt)
                {
                  sys_vread (tile_va (i * SMP_BT + tr, k * SMP_BT + kt), M, sizeof (M));
                  sys_vread (tile_va (k * SMP_BT + kt, j * SMP_BT + tc), K, sizeof (K));
                  for (int rr = 0; rr < SMP_T; ++rr)
                    for (int cc = 0; cc < SMP_T; ++cc)
                      {
                        float sum = 0.0f;
                        for (int kk = 0; kk < SMP_T; ++kk)
                          sum = sum + M[rr][kk] * K[kk][cc];
                        C[rr][cc] = C[rr][cc] - sum;
                      }
                }
              sys_vwrite (tile_va (i * SMP_BT + tr, j * SMP_BT + tc), C, sizeof (C));
              if (sys_should_stop ())
                {
                  (void)sys_atomic_add (&g_bar[2], 1u);
                  *stop = true;
                  break;
                }
            }
        }
      sched_yield ();
    }
  (void)id;
}

static void
back_substitute (void)
{
  tile_t C;
  float  rhs[SMP_B];
  float  xj[SMP_B];

  for (int ib = SMP_NB - 1; ib >= 0; --ib)
    {
      if (sys_should_stop ())
        {
          (void)sys_atomic_add (&g_bar[2], 1u);
          return;
        }
      sys_vread (b_page () + (size_t)ib * SMP_B * sizeof (float), rhs, sizeof (rhs));
      for (int jb = ib + 1; jb < SMP_NB; ++jb)
        {
          sys_vread (x_page () + (size_t)jb * SMP_B * sizeof (float), xj, sizeof (xj));
          for (int tr = 0; tr < SMP_BT; ++tr)
            for (int tc = 0; tc < SMP_BT; ++tc)
              {
                sys_vread (tile_va (ib * SMP_BT + tr, jb * SMP_BT + tc), C, sizeof (C));
                for (int r = 0; r < SMP_T; ++r)
                  {
                    float s = 0.0f;
                    for (int c = 0; c < SMP_T; ++c)
                      s = s + C[r][c] * xj[tc * SMP_T + c];
                    rhs[tr * SMP_T + r] = rhs[tr * SMP_T + r] - s;
                  }
              }
        }
      load_diag_block_normal (ib);
      lu_decompose_inplace (LU, pivot);
      lu_solve_inplace (LU, pivot, rhs);
      sys_vwrite (x_page () + (size_t)ib * SMP_B * sizeof (float), rhs, sizeof (rhs));
      sched_yield ();
    }
}

static void
solver_worker (int id)
{
  if (id == 0)
    g_cpu_main = sched_getcpu ();
  else
    g_cpu_worker = sched_getcpu ();

  bool stop = false;
  for (int k = 0; k < SMP_NB - 1; ++k)
    {
      if (id == 0)
        {
          load_diag_block_T (k);
          lu_decompose_inplace (LU, pivot);
        }
      if (sys_should_stop ())
        (void)sys_atomic_add (&g_bar[2], 1u);
      barrier_wait ();
      if (stop_requested ())
        {
          stop = true;
          break;
        }

      for (int i = k + 1; i < SMP_NB; ++i)
        if (((i - (k + 1)) & 1) == id)
          {
            bool work_stop = false;
            process_row_block (k, i, id, &work_stop);
            if (work_stop)
              break;
          }

      barrier_wait ();
      if (stop_requested ())
        {
          stop = true;
          break;
        }
      if (id == 0)
        printf ("[SMP-MAT] eliminate block %d / %d\n", k + 1, SMP_NB - 1);
    }

  if (id == 0 && !stop)
    back_substitute ();
}

/* Guest-ISA apps run on Core 1 with no thread_create(): do both halves of
 * each elimination step sequentially in this thread. */
static void
solver_single (void)
{
  g_cpu_main = sched_getcpu ();
  bool stop = false;
  for (int k = 0; k < SMP_NB - 1; ++k)
    {
      load_diag_block_T (k);
      lu_decompose_inplace (LU, pivot);
      if (sys_should_stop ())
        (void)sys_atomic_add (&g_bar[2], 1u);
      if (stop_requested ())
        {
          stop = true;
          break;
        }
      for (int i = k + 1; i < SMP_NB; ++i)
        {
          bool work_stop = false;
          process_row_block (k, i, 0, &work_stop);
          if (work_stop)
            {
              stop = true;
              break;
            }
        }
      if (sys_should_stop ())
        (void)sys_atomic_add (&g_bar[2], 1u);
      if (stop_requested ())
        {
          stop = true;
          break;
        }
      printf ("[SMP-MAT] eliminate block %d / %d\n", k + 1, SMP_NB - 1);
    }
  if (!stop)
    back_substitute ();
}

static int
worker_main (void* arg)
{
  (void)arg;
  solver_worker (1);
  return 0;
}

int
main (int argc, char** argv)
{
  g_cpu_main   = -1;
  g_cpu_worker = -1;

  g_base = (uint8_t*)mmap (NULL, map_bytes (), PROT_READ | PROT_WRITE,
                           MAP_ANONYMOUS, -1, 0);
  if (g_base == MAP_FAILED)
    {
      printf ("[SMP-MAT] mmap failed\n");
      return 1;
    }
  g_bar    = (volatile uint32_t*)bar_page ();
  g_bar[0] = 0u;
  g_bar[1] = 0u;
  g_bar[2] = 0u;
  __atomic_thread_fence (__ATOMIC_SEQ_CST);

  printf ("[SMP-MAT] 1000x1000 block solver: N=%d B=%d blocks=%d\n", SMP_N, SMP_B,
          SMP_NB);

  build_system ();
  if (sys_should_stop ())
    {
      munmap (g_base, map_bytes ());
      return -3;
    }

  uint32_t t0  = sys_cycles ();
  int      tid = sys_thread_create (worker_main, NULL);
  if (tid < 0)
    {
      /* Guest on Core 1 (no thread_create): single-thread fallback. */
      printf ("[SMP-MAT] no worker thread: single-thread mode\n");
      solver_single ();
    }
  else
    {
      printf ("[SMP-MAT] two threads (main + worker)\n");
      solver_worker (0);
      int wrc = sys_thread_join (tid);
      if (wrc != 0)
        {
          printf ("[SMP-MAT] worker returned %d\n", wrc);
          munmap (g_base, map_bytes ());
          return 1;
        }
    }
  uint32_t elapsed = sys_cycles () - t0;
  if (stop_requested () || sys_should_stop ())
    {
      printf ("[SMP-MAT] stopped\n");
      munmap (g_base, map_bytes ());
      return -3;
    }

  float maxe = 0.0f;
  float x0   = 0.0f;
  float xb[SMP_B];
  bool  ok = true;
  for (int b = 0; b < SMP_NB; ++b)
    {
      sys_vread (x_page () + (size_t)b * SMP_B * sizeof (float), xb, sizeof (xb));
      if (b == 0)
        x0 = xb[0];
      for (int r = 0; r < SMP_B; ++r)
        {
          float e = mat_fabs (xb[r] - mat_xtrue ((uint32_t)(b * SMP_B + r)));
          if (e > maxe)
            maxe = e;
          if (!(xb[r] == xb[r])) /* NaN check */
            ok = false;
        }
    }
  ok = ok && (maxe < 1e-3f);

  char     m[128];
  unsigned p = mat_cat (m, 0u, "[SMP-MAT] cpus main=");
  p          = mat_u32 (m, p, (uint32_t)g_cpu_main);
  if (g_cpu_worker >= 0)
    {
      p = mat_cat (m, p, " worker=");
      p = mat_u32 (m, p, (uint32_t)g_cpu_worker);
    }
  else
    p = mat_cat (m, p, " single-thread");
  p          = mat_cat (m, p, "  elapsed cycles=");
  p          = mat_u32 (m, p, elapsed);
  printf ("%s\n", m);

  p = mat_cat (m, 0u, "[SMP-MAT] done: x[0]=");
  p = mat_sci (m, p, x0);
  p = mat_cat (m, p, " max|x-x_true|=");
  p = mat_sci (m, p, maxe);
  p = mat_cat (m, p, ok ? "  PASS\n" : "  FAIL\n");
  printf ("%s", m);
  printf ("%s: %d check(s) failed\n",
          (argc > 0 && argv && argv[0]) ? argv[0] : "smp-mat", ok ? 0 : 1);

  munmap (g_base, map_bytes ());
  return ok ? 0 : 2;
}
