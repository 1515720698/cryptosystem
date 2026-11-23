#ifndef RTC_H
#define RTC_H

extern unsigned short TIME;

void setHour(int h);
void setMinute(int m);
void setSecond(int s);

int getHour(void);
int getMinute(void);
int getSecond(void);

#endif
