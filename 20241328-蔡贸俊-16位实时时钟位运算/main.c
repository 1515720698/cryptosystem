#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include "rtc.h"

static void printTime(const char *label)
{
    printf("%s: %02d:%02d:%02d (TIME = 0x%04X)\n",
           label, getHour(), getMinute(), getSecond(), (unsigned int)TIME);
}

int main(void)
{
    const int studentMinute = 20241328 % 100;
    const time_t now = time(NULL);
    if (now == (time_t)-1) {
        fputs("time() failed\n", stderr);
        return EXIT_FAILURE;
    }

    const struct tm *local = localtime(&now);
    if (local == NULL) {
        fputs("localtime() failed\n", stderr);
        return EXIT_FAILURE;
    }
    printf("System local time: %02d:%02d:%02d\n",
           local->tm_hour, local->tm_min, local->tm_sec);
    setHour(local->tm_hour);
    setMinute(local->tm_min);
    setSecond(local->tm_sec);
    printTime("Read back");
    const int expectedSecond = local->tm_sec / 2 * 2;
    if (getHour() != local->tm_hour || getMinute() != local->tm_min
        || getSecond() != expectedSecond) {
        fputs("System time check failed\n", stderr);
        return EXIT_FAILURE;
    }

    setMinute(studentMinute);
    printf("Minute read back: %d\n", getMinute());
    printTime("After setting student minute");
    if (getHour() != local->tm_hour || getMinute() != studentMinute
        || getSecond() != expectedSecond) {
        fputs("Minute update check failed\n", stderr);
        return EXIT_FAILURE;
    }

    /* Fixed example: prove that a minute with more 1 bits can be replaced. */
    setHour(8);
    setMinute(31);
    setSecond(42);
    printTime("Fixed example before minute update");
    setMinute(studentMinute);
    printTime("Fixed example after minute update");
    if (TIME != 0x4395u || getHour() != 8 || getMinute() != 28
        || getSecond() != 42) {
        fputs("Fixed example check failed\n", stderr);
        return EXIT_FAILURE;
    }

    setSecond(43);
    printTime("Fixed example after setting 43 seconds");
    if (TIME != 0x4395u || getSecond() != 42) {
        fputs("Odd-second check failed\n", stderr);
        return EXIT_FAILURE;
    }
    puts("All checks passed.");
    return EXIT_SUCCESS;
}
