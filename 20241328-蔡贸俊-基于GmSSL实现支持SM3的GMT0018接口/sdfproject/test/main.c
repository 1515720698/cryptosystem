#include "sdf.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

static void print_hex(const unsigned char *buf, unsigned int len)
{
    for (unsigned int i = 0; i < len; i++) {
        printf("%02x", buf[i]);
    }
}

static void digest_to_hex_str(const unsigned char *buf, unsigned int len, char *hex_out)
{
    static const char hex[] = "0123456789abcdef";
    for (unsigned int i = 0; i < len; i++) {
        hex_out[i * 2] = hex[(buf[i] >> 4) & 0x0F];
        hex_out[i * 2 + 1] = hex[buf[i] & 0x0F];
    }
    hex_out[len * 2] = '\0';
}

int main(void)
{
    void *hDev = NULL;
    void *hSes = NULL;
    int ret = SDR_OK;

    const char *expected_abc =
        "66c7f0f462eeedd9d1f2d46bdc10e4e24167c4875cf2f7a2297da02b8f4ba8e0";
    /* GB/T 32905-2016 示例 2：64 字节 "abcd" * 16 */
    const char *msg64 =
        "abcdabcdabcdabcdabcdabcdabcdabcdabcdabcdabcdabcdabcdabcdabcdabcd";
    const char *expected_64 =
        "debe9ff92275b8a138604889c18e5a4d6fdb70e5387e5765293dcba39c0c5732";

    ret = SDF_OpenDevice(&hDev);
    assert(ret == SDR_OK && hDev != NULL);
    ret = SDF_OpenSession(hDev, &hSes);
    assert(ret == SDR_OK && hSes != NULL);
    printf("Device and session opened successfully.\n");

    DEVICEINFO di;
    ret = SDF_GetDeviceInfo(hSes, &di);
    assert(ret == SDR_OK);
    printf("Issuer: %s | Device: %s | Serial: %s\n\n",
           di.IssuerName, di.DeviceName, di.DeviceSerial);

    /* Case 1: 单段一次性输入 "abc" */
    unsigned char hash1[64] = {0};
    unsigned int len1 = sizeof(hash1);
    char hex1[129];

    ret = SDF_HashInit(hSes, SGD_SM3, NULL, NULL, 0);
    assert(ret == SDR_OK);
    ret = SDF_HashUpdate(hSes, (unsigned char *)"abc", 3);
    assert(ret == SDR_OK);
    ret = SDF_HashFinal(hSes, hash1, &len1);
    assert(ret == SDR_OK && len1 == 32);
    digest_to_hex_str(hash1, len1, hex1);
    printf("[Case 1] Single-shot \"abc\" (%u bytes):\n  ", len1);
    print_hex(hash1, len1);
    printf("\n");
    assert(strcmp(hex1, expected_abc) == 0);

    /* Case 2: 分两段输入 "a" 和 "bc" */
    unsigned char hash2[64] = {0};
    unsigned int len2 = 0; /* 测试传 0 初始化输出长度指针 */
    char hex2[129];

    ret = SDF_HashInit(hSes, SGD_SM3, NULL, NULL, 0);
    assert(ret == SDR_OK);
    ret = SDF_HashUpdate(hSes, (unsigned char *)"a", 1);
    assert(ret == SDR_OK);
    ret = SDF_HashUpdate(hSes, (unsigned char *)"bc", 2);
    assert(ret == SDR_OK);
    ret = SDF_HashFinal(hSes, hash2, &len2);
    assert(ret == SDR_OK && len2 == 32);
    digest_to_hex_str(hash2, len2, hex2);
    printf("[Case 2] Segmented \"a\" + \"bc\" (%u bytes):\n  ", len2);
    print_hex(hash2, len2);
    printf("\n");
    assert(memcmp(hash1, hash2, 32) == 0);

    /* Case 3: 64 字节跨分组输入 */
    unsigned char hash3[64] = {0};
    unsigned int len3 = sizeof(hash3);
    char hex3[129];

    ret = SDF_HashInit(hSes, SGD_SM3, NULL, NULL, 0);
    assert(ret == SDR_OK);
    ret = SDF_HashUpdate(hSes, (unsigned char *)msg64, (unsigned int)strlen(msg64));
    assert(ret == SDR_OK);
    ret = SDF_HashFinal(hSes, hash3, &len3);
    assert(ret == SDR_OK && len3 == 32);
    digest_to_hex_str(hash3, len3, hex3);
    printf("[Case 3] 64-byte cross-block \"abcd...\" (%u bytes):\n  ", len3);
    print_hex(hash3, len3);
    printf("\n");
    assert(strcmp(hex3, expected_64) == 0);

    /* Case 4: 异常与边界检查 + 上下文隔离验证 */
    assert(SDF_HashInit(hSes, 0x00000099u, NULL, NULL, 0) == SDR_ALGNOTSUPPORT);
    assert(SDF_HashUpdate(hSes, (unsigned char *)"x", 1) == SDR_STEPERR);
    assert(SDF_HashFinal(hSes, hash1, &len1) == SDR_STEPERR);

    assert(SDF_HashInit(hSes, SGD_SM3, NULL, NULL, 0) == SDR_OK);
    assert(SDF_HashUpdate(hSes, NULL, 3) == SDR_INARGERR);
    assert(SDF_HashFinal(hSes, NULL, &len1) == SDR_OUTARGERR);
    unsigned int small_len = 16;
    assert(SDF_HashFinal(hSes, hash1, &small_len) == SDR_NOBUFFER);

    /* 上下文隔离：前一个未完成任务被新 Init 清除，再次计算 "abc" 仍一致 */
    unsigned char hash4[32] = {0};
    unsigned int len4 = sizeof(hash4);
    assert(SDF_HashInit(hSes, SGD_SM3, NULL, NULL, 0) == SDR_OK);
    assert(SDF_HashUpdate(hSes, (unsigned char *)"dirty_prefix", 12) == SDR_OK);
    assert(SDF_HashInit(hSes, SGD_SM3, NULL, NULL, 0) == SDR_OK);
    assert(SDF_HashUpdate(hSes, (unsigned char *)"abc", 3) == SDR_OK);
    assert(SDF_HashFinal(hSes, hash4, &len4) == SDR_OK && len4 == 32);
    assert(memcmp(hash4, hash1, 32) == 0);
    printf("[Case 4] Error checks and context isolation PASSED.\n");

    assert(SDF_CloseSession(hSes) == SDR_OK);
    assert(SDF_CloseDevice(hDev) == SDR_OK);
    printf("All SDF SM3 tests PASSED.\n");
    return 0;
}
