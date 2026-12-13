/* Minimal reproducer of Head First C p.515 (void*)(long) cast warning on Windows LLP64 */
#include <pthread.h>
#include <stdio.h>

static void *do_stuff(void *param) {
    long thread_no = (long)param;
    printf("Thread number %ld\n", thread_no);
    return (void *)(thread_no + 1);
}

int main(void) {
    pthread_t t;
    long n = 1;
    pthread_create(&t, NULL, do_stuff, (void *)n);
    void *res = NULL;
    pthread_join(t, &res);
    printf("Returned %ld\n", (long)res);
    return 0;
}
