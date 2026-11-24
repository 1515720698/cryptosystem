#include "lab.h"

#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <gmssl/sm2.h>

static const uint8_t abc[] = "abc";

static void test_sm3(void)
{
    const char *expected = "66c7f0f462eeedd9d1f2d46bdc10e4e24167c4875cf2f7a2297da02b8f4ba8e0";
    const char *empty = "1ab21d8355cfa17f8e61194831e81a8f22bec8c728fefb747ed035eb5082aa2b";
    uint8_t digest[LAB_SM3_SIZE];
    char hex[LAB_SM3_SIZE * 2 + 1];
    assert(lab_sm3(abc, 3, digest, sizeof(digest) - 1) == LAB_BUFFER);
    assert(lab_sm3(NULL, 1, digest, sizeof(digest)) == LAB_ARG);
    assert(lab_sm3(abc, 3, digest, sizeof(digest)) == LAB_OK);
    for (size_t i = 0; i < sizeof(digest); ++i) sprintf(hex + 2*i, "%02x", (unsigned)digest[i]);
    assert(strcmp(hex, expected) == 0);
    printf("SM3(abc): %s\n", hex);
    assert(lab_sm3(NULL, 0, digest, sizeof(digest)) == LAB_OK);
    for (size_t i = 0; i < sizeof(digest); ++i) sprintf(hex + 2*i, "%02x", (unsigned)digest[i]);
    assert(strcmp(hex, empty) == 0);
    puts("SM3 empty input, invalid input and short output: PASS");
}

static void test_sm2_keys(void)
{
    LAB_SESSION *a = lab_open(), *b = lab_open();
    uint8_t der[LAB_SM2_PUBLIC_MAX];
    size_t len, remaining;
    const uint8_t *p = der;
    SM2_KEY parsed = {0};
    assert(a && b);
    assert(lab_sm2_generate(a, 0) == LAB_ARG);
    assert(lab_sm2_generate(a, LAB_KEY_SLOTS + 1) == LAB_ARG);
    assert(lab_sm2_generate(a, 1) == LAB_OK);
    assert(lab_sm2_generate(a, 1) == LAB_EXISTS);
    assert(lab_sm2_export_public(b, 1, der, sizeof(der), &len) == LAB_NO_KEY);
    assert(lab_sm2_export_public(a, 1, NULL, 0, &len) == LAB_BUFFER && len > 0);
    assert(lab_sm2_export_public(a, 1, der, sizeof(der), &len) == LAB_OK);
    remaining = len;
    assert(sm2_public_key_info_from_der(&parsed, &p, &remaining) == 1 && !remaining);
    assert(lab_sm2_destroy(a, 1) == LAB_OK);
    assert(lab_sm2_export_public(a, 1, der, sizeof(der), &len) == LAB_NO_KEY);
    assert(lab_sm2_destroy(a, 1) == LAB_NO_KEY);
    assert(lab_sm2_generate(a, 1) == LAB_OK);
    printf("SM2 generate/export (%zu-byte public DER)/destroy/reuse/session isolation: PASS\n", len);
    lab_close(b);
    lab_close(a);
}

static void test_sm2(void)
{
    LAB_SESSION *s = lab_open();
    uint8_t pub[LAB_SM2_PUBLIC_MAX], sig[LAB_SM2_SIG_MAX], cipher[LAB_SM2_CIPHER_MAX], plain[8];
    size_t publen, siglen, clen, plen;
    assert(s && lab_sm2_generate(s, 1) == LAB_OK && lab_sm2_generate(s, 2) == LAB_OK);
    assert(lab_sm2_export_public(s, 1, pub, sizeof(pub), &publen) == LAB_OK);
    assert(lab_sm2_sign(s, 1, abc, 3, sig, sizeof(sig) - 1, &siglen) == LAB_BUFFER);
    assert(lab_sm2_sign(s, 1, abc, 3, sig, sizeof(sig), &siglen) == LAB_OK);
    assert(lab_sm2_verify(pub, publen, abc, 3, sig, siglen) == LAB_OK);
    assert(lab_sm2_verify(pub, publen, (const uint8_t *)"abd", 3, sig, siglen) == LAB_VERIFY);
    puts("SM2 sign/verify public-only/tampered-message rejection: PASS");
    assert(lab_sm2_encrypt(pub, publen, abc, 3, cipher, sizeof(cipher), &clen) == LAB_OK);
    assert(lab_sm2_decrypt(s, 1, cipher, clen, plain, 2, &plen) == LAB_BUFFER && plen == 0);
    assert(lab_sm2_decrypt(s, 1, cipher, clen, plain, sizeof(plain), &plen) == LAB_OK);
    assert(plen == 3 && memcmp(plain, abc, plen) == 0);
    assert(lab_sm2_decrypt(s, 2, cipher, clen, plain, sizeof(plain), &plen) == LAB_CRYPTO && !plen);
    cipher[clen - 1] ^= 1;
    assert(lab_sm2_decrypt(s, 1, cipher, clen, plain, sizeof(plain), &plen) == LAB_CRYPTO && !plen);
    assert(lab_sm2_destroy(s, 1) == LAB_OK);
    assert(lab_sm2_sign(s, 1, abc, 3, sig, sizeof(sig), &siglen) == LAB_NO_KEY);
    puts("SM2 encrypt/decrypt, wrong-key, tampered-ciphertext, short output, deleted key: PASS");
    lab_close(s);
}

static const uint8_t demo_key[LAB_SM4_KEY_SIZE] = {
    0x01,0x23,0x45,0x67,0x89,0xab,0xcd,0xef,0xfe,0xdc,0xba,0x98,0x76,0x54,0x32,0x10
};

static void test_sm4_keys(void)
{
    LAB_SESSION *s = lab_open();
    assert(s);
    assert(lab_sm4_import(s, 1, demo_key, sizeof(demo_key) - 1) == LAB_ARG);
    assert(lab_sm4_import(s, 1, demo_key, sizeof(demo_key)) == LAB_OK);
    assert(lab_sm4_generate(s, 1) == LAB_EXISTS);
    assert(lab_sm4_generate(s, 2) == LAB_OK);
    assert(lab_sm4_import(s, 2, demo_key, sizeof(demo_key)) == LAB_EXISTS);
    assert(lab_sm4_destroy(s, 2) == LAB_OK);
    assert(lab_sm4_destroy(s, 2) == LAB_NO_KEY);
    assert(lab_sm4_generate(s, 2) == LAB_OK);
    puts("SM4 import/generate/reject overwrite/destroy/reuse: PASS");
    lab_close(s);
}

static void test_sm4(void)
{
    LAB_SESSION *s = lab_open();
    const uint8_t iv[LAB_SM4_IV_SIZE] = {0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15};
    const uint8_t known[] = {
        0x43,0x01,0x69,0x3c,0x44,0x8c,0x7d,0xa7,0xcf,0xf1,0x3f,0x84,0x69,0x0f,0x7d,0xea
    };
    uint8_t cipher[LAB_SM4_MAX_INPUT + LAB_SM4_IV_SIZE];
    uint8_t plain[LAB_SM4_MAX_INPUT], max[LAB_SM4_MAX_INPUT] = {0x5a};
    uint8_t bad_iv[LAB_SM4_IV_SIZE];
    uint8_t random_iv[LAB_SM4_IV_SIZE];
    size_t clen, plen;
    assert(s && lab_sm4_import(s, 1, demo_key, sizeof(demo_key)) == LAB_OK);
    assert(lab_sm4_encrypt(s, 1, iv, abc, 3, cipher, 15, &clen) == LAB_BUFFER);
    assert(lab_sm4_encrypt(s, 1, iv, abc, 3, cipher, sizeof(cipher), &clen) == LAB_OK);
    assert(clen == sizeof(known) && memcmp(cipher, known, clen) == 0);
    printf("SM4-CBC(abc): ");
    for (size_t i = 0; i < clen; ++i) printf("%02x", (unsigned)cipher[i]);
    puts("");
    assert(lab_sm4_decrypt(s, 1, iv, cipher, clen - 1, plain, sizeof(plain), &plen) == LAB_ARG);
    assert(lab_sm4_decrypt(s, 1, iv, cipher, clen, plain, 2, &plen) == LAB_BUFFER && !plen);
    assert(lab_sm4_decrypt(s, 1, iv, cipher, clen, plain, sizeof(plain), &plen) == LAB_OK);
    assert(plen == 3 && memcmp(abc, plain, plen) == 0);
    memcpy(bad_iv, iv, sizeof(iv));
    bad_iv[15] ^= 13; /* Force the final padding byte from 13 to 0. */
    assert(lab_sm4_decrypt(s, 1, bad_iv, cipher, clen, plain, sizeof(plain), &plen) == LAB_CRYPTO && !plen);
    assert(lab_sm4_generate(s, 2) == LAB_OK);
    assert(lab_random(s, random_iv, 0) == LAB_ARG);
    assert(lab_random(s, random_iv, sizeof(random_iv)) == LAB_OK);
    assert(lab_sm4_encrypt(s, 2, random_iv, NULL, 0, cipher, sizeof(cipher), &clen) == LAB_OK);
    assert(clen == LAB_SM4_IV_SIZE);
    assert(lab_sm4_decrypt(s, 2, random_iv, cipher, clen, plain, sizeof(plain), &plen) == LAB_OK && !plen);
    assert(lab_random(s, random_iv, sizeof(random_iv)) == LAB_OK);
    assert(lab_sm4_encrypt(s, 2, random_iv, max, sizeof(max), cipher, sizeof(cipher), &clen) == LAB_OK);
    assert(clen == sizeof(cipher));
    assert(lab_sm4_decrypt(s, 2, random_iv, cipher, clen, plain, sizeof(plain), &plen) == LAB_OK);
    assert(plen == sizeof(max) && memcmp(plain, max, plen) == 0);
    assert(lab_sm4_destroy(s, 2) == LAB_OK);
    assert(lab_sm4_decrypt(s, 2, iv, cipher, clen, plain, sizeof(plain), &plen) == LAB_NO_KEY);
    puts("SM4 random IV, round trip, padding, empty/max input, short output, deleted key: PASS");
    lab_close(s);
}

int main(void)
{
    test_sm3();
    test_sm2_keys();
    test_sm2();
    test_sm4_keys();
    test_sm4();
    puts("All tests passed.");
    return 0;
}
