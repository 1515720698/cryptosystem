#include <limits.h>
#include "rtc.h"

_Static_assert(USHRT_MAX == 0xFFFFu, "TIME requires a 16-bit unsigned short");

unsigned short TIME = 0;

#define HOUR_SHIFT   11u
#define MINUTE_SHIFT  5u
#define SECOND_SHIFT  0u

#define HOUR_MASK   (0x1Fu << HOUR_SHIFT)
#define MINUTE_MASK (0x3Fu << MINUTE_SHIFT)
#define SECOND_MASK (0x1Fu << SECOND_SHIFT)

/* Invalid inputs leave TIME unchanged. */
void setHour(int h)
{
    if (h < 0 || h > 23)
        return;

    TIME = (unsigned short)((TIME & ~HOUR_MASK)
                            | ((unsigned int)h << HOUR_SHIFT));
}

void setMinute(int m)
{
    if (m < 0 || m > 59)
        return;

    TIME = (unsigned short)((TIME & ~MINUTE_MASK)
                            | ((unsigned int)m << MINUTE_SHIFT));
}

void setSecond(int s)
{
    if (s < 0 || s > 59)
        return;

    /* For nonnegative seconds, shifting right once computes s / 2. */
    TIME = (unsigned short)((TIME & ~SECOND_MASK)
                            | ((unsigned int)s >> 1));
}

int getHour(void)
{
    return (int)((TIME & HOUR_MASK) >> HOUR_SHIFT);
}

int getMinute(void)
{
    return (int)((TIME & MINUTE_MASK) >> MINUTE_SHIFT);
}

int getSecond(void)
{
    return (int)((TIME & SECOND_MASK) << 1);
}
