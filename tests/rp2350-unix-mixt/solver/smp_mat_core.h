/*
 * smp_mat_core.h - /smp-mat-arm.elf and /smp-mat-riscv.elf:
 *                  two-thread parallel block linear solver (UnixLite app).
 *
 * Port of the upstream Pico 2 `smp-mat-test` parallel block elimination to
 * the dynamic .ELF app model (libunix + sys_thread_create):
 *   - N = 100, B = 25: four blocks; a strictly diagonally dominant system
 *     generated deterministically (mat_common.h), so no large duplicate
 *     matrix is needed;
 *   - two threads (main + one worker) alternate the row blocks below the
 *     pivot block and synchronize with generation barriers;
 *   - barriers use a private VRAM word through sys_atomic_add(), which is
 *     serialized by the OS's SIO spinlock 31 on both cores (plain LDREX /
 *     STREX is only per-core on RP2350);
 *   - block results are compared with a classical in-place LU solve.
 *
 * The main thread and one worker thread share the process's private SRAM
 * globals and TLB address space.
 */

#include "unix.h"
#include "mat_common.h"
#include <stdbool.h>

UNIX_APP_NEEDS (.stack = 6144, .heap = 1024, .thread_stack = 4096);

#define SMP_N 100
#define SMP_B 25

static float A[SMP_N][SMP_N];
static float b[SMP_N];
static float x_block[SMP_N];
static float x_classic[SMP_N];

/* Shared LU factor of A_kk^T (written by thread 0 before the first barrier). */
static float LU_k[SMP_B][SMP_B];
static int   pivot_k[SMP_B];

/* Per-thread M = A_ik * A_kk^-1 workspace. */
static float M[2][SMP_B][SMP_B];

/* Barrier words: in the app's private VRAM window, accessed only with
 * sys_atomic_add() (cross-core safe; volatile SRAM reads/writes are not
 * guaranteed atomic between the two M33 cores). */
static volatile uint32_t* g_bar;
static volatile int       g_cpu_main;
static volatile int       g_cpu_worker;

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
lu_decompose (const float src[SMP_B][SMP_B], float lu[SMP_B][SMP_B],
              int pivot[SMP_B])
{
  for (int i = 0; i < SMP_B; ++i)
    {
      for (int j = 0; j < SMP_B; ++j)
        lu[i][j] = src[i][j];
      pivot[i] = i;
    }
  for (int i = 0; i < SMP_B; ++i)
    {
      float max_val = 0.0f;
      int   max_row = i;
      for (int r = i; r < SMP_B; ++r)
        {
          float v = mat_fabs (lu[r][i]);
          if (v > max_val)
            {
              max_val = v;
              max_row = r;
            }
        }
      if (max_val < 1e-12f)
        return false;
      if (max_row != i)
        {
          int t = pivot[i];
          pivot[i] = pivot[max_row];
          pivot[max_row] = t;
          for (int c = 0; c < SMP_B; ++c)
            {
              float f = lu[i][c];
              lu[i][c] = lu[max_row][c];
              lu[max_row][c] = f;
            }
        }
      for (int r = i + 1; r < SMP_B; ++r)
        {
          float factor = lu[r][i] / lu[i][i];
          lu[r][i] = factor;
          for (int c = i + 1; c < SMP_B; ++c)
            lu[r][c] = lu[r][c] - factor * lu[i][c];
        }
    }
  return true;
}

static void
lu_solve (const float lu[SMP_B][SMP_B], const int pivot[SMP_B],
          const float y[SMP_B], float x[SMP_B])
{
  float t[SMP_B];
  for (int i = 0; i < SMP_B; ++i)
    {
      t[i] = y[pivot[i]];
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

/* A_ik is in normal block layout; LU_k is the factorization of A_kk^T.
 * Writes M = A_ik * A_kk^-1 into m (normal block layout). */
static void
solve_multiplier_block (int row_block, int k_block, int id)
{
  float (*m)[SMP_B] = M[id];
  /* Transpose A_ik into m: m[a][b] = A_ik[b][a]. */
  for (int a = 0; a < SMP_B; ++a)
    for (int c = 0; c < SMP_B; ++c)
      m[a][c] = A[row_block * SMP_B + c][k_block * SMP_B + a];

  /* Solve every column of A_ik^T against LU_k, in place. */
  for (int col = 0; col < SMP_B; ++col)
    {
      float y[SMP_B];
      float x[SMP_B];
      for (int r = 0; r < SMP_B; ++r)
        y[r] = m[r][col];
      lu_solve (LU_k, pivot_k, y, x);
      for (int r = 0; r < SMP_B; ++r)
        m[r][col] = x[r];
    }

  /* Transpose m back to normal M: new[r][c] = old[c][r]. */
  for (int r = 0; r < SMP_B; ++r)
    for (int c = r + 1; c < SMP_B; ++c)
      {
        float t = m[r][c];
        m[r][c] = m[c][r];
        m[c][r] = t;
      }
}

static void
update_row_block (int row_block, int k_block, int id)
{
  const int num_blocks = SMP_N / SMP_B;
  const float (*m)[SMP_B] = M[id];

  for (int jb = k_block + 1; jb < num_blocks; ++jb)
    {
      for (int r = 0; r < SMP_B; ++r)
        {
          float row[SMP_B];
          for (int c = 0; c < SMP_B; ++c)
            row[c] = A[row_block * SMP_B + r][jb * SMP_B + c];
          for (int kk = 0; kk < SMP_B; ++kk)
            {
              float        f = m[r][kk];
              const float* krow = &A[k_block * SMP_B + kk][jb * SMP_B];
              for (int c = 0; c < SMP_B; ++c)
                row[c] = row[c] - f * krow[c];
            }
          for (int c = 0; c < SMP_B; ++c)
            A[row_block * SMP_B + r][jb * SMP_B + c] = row[c];
        }
    }

  for (int r = 0; r < SMP_B; ++r)
    {
      float sum = 0.0f;
      for (int kk = 0; kk < SMP_B; ++kk)
        sum = sum + m[r][kk] * b[k_block * SMP_B + kk];
      b[row_block * SMP_B + r] = b[row_block * SMP_B + r] - sum;
    }
}

static void
solver_worker (int id)
{
  const int num_blocks = SMP_N / SMP_B;
  if (id == 0)
    g_cpu_main = sched_getcpu ();
  else
    g_cpu_worker = sched_getcpu ();

  for (int k = 0; k < num_blocks - 1; ++k)
    {
      if (id == 0)
        {
          /* M[0] is idle before the barrier: use it for A_kk^T. */
          float (*src)[SMP_B] = M[0];
          for (int i = 0; i < SMP_B; ++i)
            for (int j = 0; j < SMP_B; ++j)
              src[i][j] = A[k * SMP_B + j][k * SMP_B + i]; /* A_kk^T */
          if (!lu_decompose (src, LU_k, pivot_k))
            printf ("[SMP-MAT] singular pivot block %d\n", k);
        }

      barrier_wait ();

      for (int ib = k + 1; ib < num_blocks; ++ib)
        {
          if (((ib - (k + 1)) & 1) == id)
            {
              solve_multiplier_block (ib, k, id);
              update_row_block (ib, k, id);
            }
        }

      barrier_wait ();
    }

  if (id == 0)
    {
      for (int ib = num_blocks - 1; ib >= 0; --ib)
        {
          float temp_bi[SMP_B];
          for (int r = 0; r < SMP_B; ++r)
            temp_bi[r] = b[ib * SMP_B + r];

          for (int jb = ib + 1; jb < num_blocks; ++jb)
            for (int r = 0; r < SMP_B; ++r)
              {
                float sum = 0.0f;
                for (int c = 0; c < SMP_B; ++c)
                  sum = sum + A[ib * SMP_B + r][jb * SMP_B + c]
                                  * x_block[jb * SMP_B + c];
                temp_bi[r] = temp_bi[r] - sum;
              }

          float (*aii)[SMP_B] = M[0];
          for (int r = 0; r < SMP_B; ++r)
            for (int c = 0; c < SMP_B; ++c)
              aii[r][c] = A[ib * SMP_B + r][ib * SMP_B + c];
          if (!lu_decompose (aii, LU_k, pivot_k))
            printf ("[SMP-MAT] singular back-substitution block %d\n", ib);
          lu_solve (LU_k, pivot_k, temp_bi, &x_block[ib * SMP_B]);
        }
    }

  barrier_wait (); /* both threads finish before the worker returns */
}

static void
build_system (void)
{
  for (int r = 0; r < SMP_N; ++r)
    {
      float rsum = 0.0f;
      float bi   = 0.0f;
      for (int c = 0; c < SMP_N; ++c)
        {
          if (r == c)
            continue;
          float v = mat_offdiag ((uint32_t)r, (uint32_t)c);
          A[r][c] = v;
          rsum    = rsum + mat_fabs (v);
          bi      = bi + v * mat_xtrue ((uint32_t)c);
        }
      float d = rsum + 5.0f;
      A[r][r] = d;
      b[r]    = bi + d * mat_xtrue ((uint32_t)r);
    }
}

static bool
solve_classical (void)
{
  int pivot[SMP_N];
  for (int i = 0; i < SMP_N; ++i)
    pivot[i] = i;

  for (int i = 0; i < SMP_N; ++i)
    {
      float max_val = 0.0f;
      int   max_row = i;
      for (int r = i; r < SMP_N; ++r)
        {
          float v = mat_fabs (A[r][i]);
          if (v > max_val)
            {
              max_val = v;
              max_row = r;
            }
        }
      if (max_val < 1e-12f)
        return false;
      if (max_row != i)
        {
          int t = pivot[i];
          pivot[i] = pivot[max_row];
          pivot[max_row] = t;
          for (int c = 0; c < SMP_N; ++c)
            {
              float f = A[i][c];
              A[i][c] = A[max_row][c];
              A[max_row][c] = f;
            }
        }
      for (int r = i + 1; r < SMP_N; ++r)
        {
          float factor = A[r][i] / A[i][i];
          A[r][i] = factor;
          for (int c = i + 1; c < SMP_N; ++c)
            A[r][c] = A[r][c] - factor * A[i][c];
        }
    }

  float temp[SMP_N];
  for (int i = 0; i < SMP_N; ++i)
    {
      temp[i] = b[pivot[i]];
      for (int j = 0; j < i; ++j)
        temp[i] = temp[i] - A[i][j] * temp[j];
    }
  for (int i = SMP_N - 1; i >= 0; --i)
    {
      float v = temp[i];
      for (int j = i + 1; j < SMP_N; ++j)
        v = v - A[i][j] * x_classic[j];
      x_classic[i] = v / A[i][i];
    }
  return true;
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
  (void)argc;
  g_cpu_main   = -1;
  g_cpu_worker = -1;

  void* bar = mmap (NULL, 4096u, PROT_READ | PROT_WRITE, MAP_ANONYMOUS, -1, 0);
  if (bar == MAP_FAILED)
    {
      printf ("[SMP-MAT] barrier mmap failed\n");
      return 1;
    }
  g_bar    = (volatile uint32_t*)bar;
  g_bar[0] = 0u;
  g_bar[1] = 0u;
  __atomic_thread_fence (__ATOMIC_SEQ_CST);

  printf ("[SMP-MAT] parallel block solver: N=%d B=%d blocks=%d threads=2\n",
          SMP_N, SMP_B, SMP_N / SMP_B);

  build_system ();

  uint32_t t0 = sys_cycles ();
  int       tid = sys_thread_create (worker_main, NULL);
  if (tid < 0)
    {
      printf ("[SMP-MAT] sys_thread_create failed\n");
      return 1;
    }
  solver_worker (0);
  int wrc = sys_thread_join (tid);
  uint32_t block_cycles = sys_cycles () - t0;
  if (wrc != 0)
    {
      printf ("[SMP-MAT] worker returned %d\n", wrc);
      return 1;
    }

  /* The block solver modified A and b; rebuild the same system for the
   * ground-truth classical solve. */
  build_system ();
  uint32_t t1 = sys_cycles ();
  bool     classic_ok = solve_classical ();
  uint32_t classic_cycles = sys_cycles () - t1;

  if (!classic_ok)
    {
      printf ("[SMP-MAT] classical solve found a singular pivot\n");
      return 1;
    }

  float max_diff = 0.0f;
  float sum_diff = 0.0f;
  float max_true = 0.0f;
  for (int i = 0; i < SMP_N; ++i)
    {
      float d = mat_fabs (x_block[i] - x_classic[i]);
      if (d > max_diff)
        max_diff = d;
      sum_diff = sum_diff + d;
      float e = mat_fabs (x_block[i] - mat_xtrue ((uint32_t)i));
      if (e > max_true)
        max_true = e;
    }

  bool pass = (max_diff < 0.01f) && (max_true < 0.05f);
  /* cycles -> microseconds at the 250 MHz RP2350 clock (informational). */
  uint32_t block_us   = block_cycles / 250u;
  uint32_t classic_us = classic_cycles / 250u;
  uint32_t speedup_pct
      = block_cycles ? (classic_cycles / (block_cycles / 100u + 1u)) : 0u;
  uint32_t max_u1e5   = (uint32_t)(max_diff * 100000.0f + 0.5f);
  uint32_t sum_u1e5   = (uint32_t)(sum_diff * 100000.0f + 0.5f);
  uint32_t true_u1e5  = (uint32_t)(max_true * 100000.0f + 0.5f);

  printf ("[SMP-MAT] cpus: main=%d worker=%d\n", g_cpu_main, g_cpu_worker);
  printf ("[SMP-MAT] block cycles=%lu (%lu us) classical cycles=%lu (%lu us) ratio=%lu%%\n",
          (unsigned long)block_cycles, (unsigned long)block_us,
          (unsigned long)classic_cycles, (unsigned long)classic_us,
          (unsigned long)speedup_pct);
  printf ("[SMP-MAT] max|block-classic|=0.%05lu sum=0.%05lu max|block-xtrue|=0.%05lu\n",
          (unsigned long)max_u1e5, (unsigned long)sum_u1e5,
          (unsigned long)true_u1e5);
  printf ("[SMP-MAT] done: %s\n", pass ? "PASS" : "FAIL");
  printf ("%s: %d check(s) failed\n", (argc > 0 && argv && argv[0]) ? argv[0] : "smp-mat",
          pass ? 0 : 1);
  return pass ? 0 : 1;
}
