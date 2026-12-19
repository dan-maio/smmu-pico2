# Portable shim reference (from `smp_mat_clean.c` / `smp_mat_cpp.cpp`)

Use these patterns when one source must build both on hosted Linux and in
UnixMixt (Pico 2 / WeAct, ARM root or RISC-V root, native or guest).

## C skeleton

```c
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
#include "unix.h"                 /* UnixLite libunix only */
#endif

#include "my_common.h"

#ifndef __linux__
UNIX_APP_NEEDS (.stack = 8192, .heap = 512, .thread_stack = 8192);
#endif
```

Shared header:

```c
#ifndef MY_COMMON_H
#define MY_COMMON_H

#ifndef __linux__
#include "../../rp2350-unix-lite/unix_abi.h"
#else
#include <stdint.h>
#endif

/* inline helpers that use only uint32_t/float, no OS calls */
#endif
```

### C thread/barrier wrapper

```c
#ifdef __linux__
#include <pthread.h>
struct thread_handle { pthread_t thread; int (*fn) (void*); void* arg; int rc; };
static void* linux_thread_entry (void* p)
{
  struct thread_handle* h = (struct thread_handle*)p;
  h->rc = h->fn (h->arg);
  return NULL;
}
static bool thread_start (struct thread_handle* h, int (*fn) (void*), void* arg)
{
  h->fn = fn; h->arg = arg; h->rc = 0;
  return pthread_create (&h->thread, NULL, linux_thread_entry, h) == 0;
}
static int thread_join (struct thread_handle* h)
{
  (void)pthread_join (h->thread, NULL);
  return h->rc;
}
static pthread_barrier_t g_barrier;
static bool barrier_init (void) { return pthread_barrier_init (&g_barrier, NULL, 2u) == 0; }
static void barrier_finish (void) { pthread_barrier_destroy (&g_barrier); }
static void barrier_wait (void) { (void)pthread_barrier_wait (&g_barrier); }
#define MMAP_FLAGS (MAP_PRIVATE | MAP_ANONYMOUS)
static inline void page_read (const void* va, void* dst, size_t len) { memcpy (dst, va, len); }
static inline void page_write (void* va, const void* src, size_t len) { memcpy (va, src, len); }
static inline bool should_stop (void) { return false; }
static inline uint32_t now_ticks (void)
{
  struct timespec ts;
  (void)clock_gettime (CLOCK_MONOTONIC, &ts);
  return (uint32_t)((uint64_t)ts.tv_sec * 1000000u + (uint64_t)ts.tv_nsec / 1000u);
}
#else /* UnixLite */
struct thread_handle { int tid; };
static bool thread_start (struct thread_handle* h, int (*fn) (void*), void* arg)
{
  h->tid = sys_thread_create (fn, arg);
  return h->tid >= 0;           /* false for guests (returns -1) */
}
static int thread_join (struct thread_handle* h) { return sys_thread_join (h->tid); }

/* Barrier words live on the last VRAM page: [0] count, [1] generation,
 * [2] stop. sys_atomic_add on VRAM is serialized across cores by SIO lock 31. */
static volatile uint32_t* g_bar;
static bool barrier_init (void)
{
  g_bar[0] = 0u; g_bar[1] = 0u; g_bar[2] = 0u;
  __atomic_thread_fence (__ATOMIC_SEQ_CST);
  return true;
}
static void barrier_finish (void) {}
static void barrier_wait (void)
{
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
          if (++spins < 64u) sched_yield ();
          else usleep (1000u);
        }
    }
}
#define MMAP_FLAGS MAP_ANONYMOUS
static inline void page_read (const void* va, void* dst, size_t len)
{
  (void)sys_vread (va, dst, (uint32_t)len);
}
static inline void page_write (void* va, const void* src, size_t len)
{
  (void)sys_vwrite (va, src, (uint32_t)len);
}
static inline bool should_stop (void) { return sys_should_stop () != 0; }
static inline uint32_t now_ticks (void) { return sys_cycles (); }
#endif
```

For a 2-thread stop flag on UnixLite use `sys_atomic_add (&g_bar[2], 0u)` /
`sys_atomic_add (&g_bar[2], 1u)`; on Linux return false/use `std::atomic`.

### Single-thread fallback and progress

```c
bool two = thread_start (&worker, worker_main, NULL);
if (two)
  {
    printf ("two threads (main + worker)\n");
    solver_run (0, false);
    int wrc = thread_join (&worker);
    if (wrc != 0) { /* cleanup */ return 1; }
  }
else
  {
    printf ("no worker thread: single-thread mode\n");
    solver_run (0, true);
  }
```

Inside the row-block loop, print liveness only in single-thread mode:

```c
for (int i = k + 1; i < NB; ++i)
  if (single || (((i - (k + 1)) & 1) == id))
    {
      bool work_stop = false;
      process_row_block (k, i, &work_stop);
      if (single && id == 0 && !work_stop)
        printf ("[MY-APP] block %d / %d row %d / %d\n",
                k + 1, NB - 1, i - k, NB - 1 - k);
      if (work_stop) { stop = true; break; }
    }
```

## C++ skeleton (mirrors `smp_mat_cpp.cpp`)

```cpp
#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __linux__
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <cstring>
#include <mutex>
#include <sched.h>
#include <sys/mman.h>
#include <thread>
using std::printf;
#else
#include "unix.h"
#endif

#include "my_common.h"

#ifndef __linux__
UNIX_APP_NEEDS (.stack = 8192, .heap = 512, .thread_stack = 8192);
#endif
```

Linux platform layer: `std::thread` wrapper (`Worker::start/join`),
`std::mutex` + `condition_variable` 2-party `Barrier`, `std::chrono::
steady_clock` ticks, `std::memcpy` page copy, `sched_getcpu()`, `false`
stop. UnixLite: `sys_thread_create`/`sys_thread_join`, VRAM atomic
`Barrier` (`sys_atomic_add`), `sys_vread`/`sys_vwrite`,
`sys_cycles`, `sys_should_stop`, `sched_getcpu()`.

C++ notes from the working example:
- Keep `std::thread`/`std::mutex`/`std::printf` only in the `__linux__`
  branch; board branch uses libunix `printf` (or `using std::printf` only
  under Linux).
- Static file-scope objects work on board: loader runs `.init_array` and
  the C++ runtime is supplied by OS/supervisor.
- A `Worker` destructor should join a joinable `std::thread`; on board
  `start()` returns `tid >= 0` (false for guest, then call single-thread
  path).
- `std::chrono` / `#include <chrono>` must not appear in UnixLite branch.
- `platform_should_stop` / `now_ticks` / `page_read/write` / `mmap` flags
  must have the same names on both sides so algorithm code is identical.
