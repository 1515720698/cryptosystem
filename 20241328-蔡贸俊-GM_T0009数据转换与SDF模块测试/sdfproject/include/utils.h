#ifndef _UTILS_H_
#define _UTILS_H_

#include <stddef.h>
#include <stdint.h>

/**
 * 将 0~15 的整数转换为对应的十六进制大写字符。
 */
char Hex2Char(int i);

/**
 * GM/T 0009-2023 (6.1) 位串到 8 位字节串的转换。
 *
 * @param bits 输入位串（由 '0'/'1' 字符组成），至少包含 blen 个字符
 * @param blen 位串长度（比特数）
 * @param out  输出字节串缓冲区，容量至少为 (blen + 7) / 8 字节
 * @param mlen 输出字节串长度（字节数），等于 (blen + 7) / 8
 * @return 0 表示成功，-1 表示参数非法或包含非 '0'/'1' 字符
 */
int BitStrToOctetStr(const char *bits, size_t blen, uint8_t *out, size_t *mlen);

/**
 * GM/T 0009-2023 (6.2) 8 位字节串到位串的转换。
 *
 * @param in   输入 8 位字节串
 * @param mlen 输入字节长度
 * @param bits 输出位串缓冲区（'0'/'1' 字符串，以 '\0' 结尾），容量至少为 8 * mlen + 1
 * @param blen 可选输出参数，返回位串长度 8 * mlen（可为 NULL）
 * @return 0 表示成功，-1 表示参数非法
 */
int OctetStrToBitStr(const uint8_t *in, size_t mlen, char *bits, size_t *blen);

/**
 * GM/T 0009-2023 (6.3) 整数到 8 位字节串的转换（大端序）。
 * 要求满足 2^(8 * mlen) > x。
 *
 * @param x    非负整数
 * @param mlen 期望输出的 8 位字节串长度（>= 1）
 * @param out  输出字节串缓冲区，容量至少为 mlen 字节
 * @return 0 表示成功，-1 表示参数非法或 x 超出 mlen 字节可表示范围
 */
int IntToOctetStr(uint64_t x, size_t mlen, uint8_t *out);

/**
 * GM/T 0009-2023 (6.4) 8 位字节串到整数的转换（大端序）。
 *
 * @param in   输入 8 位字节串
 * @param mlen 输入字节串长度（>= 1）
 * @param x    输出非负整数指针
 * @return 0 表示成功，-1 表示参数非法或数值超出 uint64_t 表示范围
 */
int OctetStrToInt(const uint8_t *in, size_t mlen, uint64_t *x);

#endif
