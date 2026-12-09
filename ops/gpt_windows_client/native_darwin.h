#ifndef VESYA_GPT_NATIVE_DARWIN_H
#define VESYA_GPT_NATIVE_DARWIN_H
#include <stddef.h>
#include <stdint.h>
#include <Security/Security.h>

enum { gpt_keychain_not_found = errSecItemNotFound };
int32_t gpt_read_credential(void **data, size_t *size);
int32_t gpt_write_credential(const void *data, size_t size);
void gpt_free_credential(void *data, size_t size);
int gpt_prompt_credential(int retry, char **username, char **password);
void gpt_notice(const char *message);
void gpt_run_app(void);
#endif
