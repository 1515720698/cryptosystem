#include <stdio.h>
#include "util.h"

char HStr = {'0', '1', '2', '3', '4', '5', '6', '7', '8', '9', 'A', 'B', 'C', 'D', 'E', 'F' };
char Hex2Char(int i){
/*	
    if(i>=0 && i<= 9)
        return i + 0x30;
        //return i + '0'
    if(i>=10 && i<=15)
        return i + 0x37;
       // return  i + 'A' - 10;
*/
    return HStr[i];
}
