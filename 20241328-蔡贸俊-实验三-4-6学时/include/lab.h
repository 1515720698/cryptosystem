#ifndef LAB_H
#define LAB_H

#include <stddef.h>
#include <stdint.h>

enum {
    LAB_OK = 0, LAB_ARG = -1, LAB_BUFFER = -2, LAB_CRYPTO = -3,
    LAB_NO_KEY = -4, LAB_EXISTS = -5, LAB_VERIFY = -6
};

#define LAB_SM3_SIZE 32
#define LAB_KEY_SLOTS 4
#define LAB_SM4_KEY_SIZE 16
#define LAB_SM4_IV_SIZE 16
#define LAB_SM4_MAX_INPUT 4096
#define LAB_SM2_PUBLIC_MAX 256
#define LAB_SM2_SIG_MAX 72
#define LAB_SM2_PLAIN_MAX 255
#define LAB_SM2_CIPHER_MAX 366

typedef struct lab_session LAB_SESSION;

LAB_SESSION *lab_open(void);
void lab_close(LAB_SESSION *s);
int lab_random(const LAB_SESSION *s, uint8_t *out, size_t len);

/* Slots are 1 through LAB_KEY_SLOTS, with independent SM2 and SM4 tables.
 * Generation/import rejects occupied slots. No private-key export interface. */
int lab_sm2_generate(LAB_SESSION *s, unsigned slot);
int lab_sm2_export_public(const LAB_SESSION *s, unsigned slot, uint8_t *out,
                          size_t cap, size_t *len);
int lab_sm2_destroy(LAB_SESSION *s, unsigned slot);

/* Message signature uses SM2_DEFAULT_ID. Verification/encryption use only
 * the exported public DER. Decryption/signing use the session's private key.
 * Output and input buffers must not overlap. */
int lab_sm2_sign(const LAB_SESSION *s, unsigned slot, const uint8_t *msg,
                 size_t n, uint8_t *sig, size_t cap, size_t *siglen);
int lab_sm2_verify(const uint8_t *der, size_t derlen, const uint8_t *msg,
                   size_t n, const uint8_t *sig, size_t siglen);
int lab_sm2_encrypt(const uint8_t *der, size_t derlen, const uint8_t *in,
                    size_t n, uint8_t *out, size_t cap, size_t *len);
int lab_sm2_decrypt(const LAB_SESSION *s, unsigned slot, const uint8_t *in,
                    size_t n, uint8_t *out, size_t cap, size_t *len);

int lab_sm4_generate(LAB_SESSION *s, unsigned slot);
int lab_sm4_import(LAB_SESSION *s, unsigned slot, const uint8_t *key, size_t len);
int lab_sm4_destroy(LAB_SESSION *s, unsigned slot);

/* CBC + PKCS#7. Encrypt with a fresh random IV per message in real use.
 * The API receives the IV separately; output must not overlap input or IV.
 * CBC alone does not authenticate the message. */
int lab_sm4_encrypt(const LAB_SESSION *s, unsigned slot,
                    const uint8_t iv[LAB_SM4_IV_SIZE], const uint8_t *in,
                    size_t n, uint8_t *out, size_t cap, size_t *len);
int lab_sm4_decrypt(const LAB_SESSION *s, unsigned slot,
                    const uint8_t iv[LAB_SM4_IV_SIZE], const uint8_t *in,
                    size_t n, uint8_t *out, size_t cap, size_t *len);

/* NULL input is permitted only for an empty message. */
int lab_sm3(const uint8_t *in, size_t len, uint8_t *out, size_t cap);

#endif
