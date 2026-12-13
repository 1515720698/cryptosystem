/*
 * Week 12 Practice Demo: POSIX Threads, Race Condition, Mutex Granularity,
 * and Portable Pointer-Integer Passing (Head First C Chapter 12)
 */
#include <errno.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#define NUM_THREADS 20
#define ITERS_PER_THREAD 100000
#define INITIAL_BEERS (NUM_THREADS * ITERS_PER_THREAD)

static int g_beers = INITIAL_BEERS;
static pthread_mutex_t g_beers_lock = PTHREAD_MUTEX_INITIALIZER;

static double elapsed_ms(struct timespec a, struct timespec b) {
    return (double)(b.tv_sec - a.tv_sec) * 1000.0 + (double)(b.tv_nsec - a.tv_nsec) / 1e6;
}

static void fail_if(int rc, const char *msg) {
    if (rc != 0) {
        fprintf(stderr, "%s: %s\n", msg, strerror(rc));
        exit(1);
    }
}

/* 1. Unsynchronized worker (demonstrates race condition) */
static void *drink_unsafe(void *arg) {
    (void)arg;
    for (int i = 0; i < ITERS_PER_THREAD; i++) {
        /* volatile read-modify-write prevents compiler from collapsing the loop into g_beers -= 100000 */
        int cur = *(volatile int *)&g_beers;
        *(volatile int *)&g_beers = cur - 1;
    }
    return NULL;
}

/* 2A. Coarse-grained mutex (Head First C p.516 Version A) */
static void *drink_coarse(void *arg) {
    (void)arg;
    pthread_mutex_lock(&g_beers_lock);
    for (int i = 0; i < ITERS_PER_THREAD; i++) {
        g_beers = g_beers - 1;
    }
    int snapshot = g_beers;
    pthread_mutex_unlock(&g_beers_lock);
    printf("  [Coarse] snapshot=%d\n", snapshot);
    return NULL;
}

/* 2B. Fine-grained mutex (Head First C p.516 Version B) */
static void *drink_fine(void *arg) {
    (void)arg;
    for (int i = 0; i < ITERS_PER_THREAD; i++) {
        pthread_mutex_lock(&g_beers_lock);
        g_beers = g_beers - 1;
        pthread_mutex_unlock(&g_beers_lock);
    }
    pthread_mutex_lock(&g_beers_lock);
    int snapshot = g_beers;
    pthread_mutex_unlock(&g_beers_lock);
    printf("  [Fine]   snapshot=%d\n", snapshot);
    return NULL;
}

/* 3. Portable integer <-> void* passing using intptr_t */
static void *worker_intptr(void *param) {
    intptr_t id = (intptr_t)param;
    printf("  thread_id=%lld (sizeof(long)=%zu, sizeof(void*)=%zu, sizeof(intptr_t)=%zu)\n",
           (long long)id, sizeof(long), sizeof(void *), sizeof(intptr_t));
    return (void *)(id + 100);
}

/* 4. Deadlock prevention via fixed lock ordering */
static pthread_mutex_t lock_a = PTHREAD_MUTEX_INITIALIZER;
static pthread_mutex_t lock_b = PTHREAD_MUTEX_INITIALIZER;
static int account_a = 1000;
static int account_b = 1000;

static void *transfer_ordered(void *param) {
    intptr_t dir = (intptr_t)param;
    for (int i = 0; i < 1000; i++) {
        /* Always acquire lock_a before lock_b regardless of transfer direction */
        pthread_mutex_lock(&lock_a);
        pthread_mutex_lock(&lock_b);
        if (dir == 0) {
            account_a -= 1;
            account_b += 1;
        } else {
            account_b -= 1;
            account_a += 1;
        }
        pthread_mutex_unlock(&lock_b);
        pthread_mutex_unlock(&lock_a);
    }
    return NULL;
}

static double run_beer_experiment(const char *label, void *(*fn)(void *)) {
    pthread_t threads[NUM_THREADS];
    struct timespec t0, t1;
    g_beers = INITIAL_BEERS;
    clock_gettime(CLOCK_MONOTONIC, &t0);
    for (int i = 0; i < NUM_THREADS; i++) {
        fail_if(pthread_create(&threads[i], NULL, fn, NULL), "pthread_create");
    }
    for (int i = 0; i < NUM_THREADS; i++) {
        fail_if(pthread_join(threads[i], NULL), "pthread_join");
    }
    clock_gettime(CLOCK_MONOTONIC, &t1);
    double ms = elapsed_ms(t0, t1);
    printf("[%s] final beers = %d (expected 0), elapsed = %.2f ms\n", label, g_beers, ms);
    return ms;
}

int main(void) {
    printf("=== 1. Unsynchronized Race Condition Demo ===\n");
    for (int run = 1; run <= 3; run++) {
        char lbl[32];
        snprintf(lbl, sizeof(lbl), "Unsafe Run %d", run);
        run_beer_experiment(lbl, drink_unsafe);
    }

    printf("\n=== 2A. Coarse-Grained Mutex (Version A) ===\n");
    double ms_coarse = run_beer_experiment("Coarse Mutex", drink_coarse);

    printf("\n=== 2B. Fine-Grained Mutex (Version B) ===\n");
    double ms_fine = run_beer_experiment("Fine Mutex", drink_fine);
    printf("Speed ratio (Fine / Coarse) = %.2fx\n", ms_fine / (ms_coarse > 0.001 ? ms_coarse : 0.001));

    printf("\n=== 3. Portable intptr_t Argument & Return Value ===\n");
    pthread_t pt[3];
    for (intptr_t i = 0; i < 3; i++) {
        fail_if(pthread_create(&pt[i], NULL, worker_intptr, (void *)i), "pthread_create");
    }
    for (intptr_t i = 0; i < 3; i++) {
        void *res = NULL;
        fail_if(pthread_join(pt[i], &res), "pthread_join");
        printf("  joined thread %lld -> returned %lld\n", (long long)i, (long long)(intptr_t)res);
    }

    printf("\n=== 4. Deadlock-Free Ordered Locking ===\n");
    pthread_t tx[4];
    for (intptr_t i = 0; i < 4; i++) {
        fail_if(pthread_create(&tx[i], NULL, transfer_ordered, (void *)(i % 2)), "pthread_create");
    }
    for (int i = 0; i < 4; i++) {
        fail_if(pthread_join(tx[i], NULL), "pthread_join");
    }
    printf("  account_a=%d, account_b=%d, sum=%d (expected 2000)\n",
           account_a, account_b, account_a + account_b);

    pthread_mutex_destroy(&g_beers_lock);
    pthread_mutex_destroy(&lock_a);
    pthread_mutex_destroy(&lock_b);
    return 0;
}
