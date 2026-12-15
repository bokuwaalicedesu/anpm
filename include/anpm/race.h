#pragma once
#include <stddef.h>
#ifdef __cplusplus
extern "C" {
#endif
/* Add the original program first, then its immutable language extensions.
   Seal before concurrent reads. The caller owns the handle and returned text. */
void *anpm_race_new(void);
int anpm_race_add(void *reader, const char *owner, const char *program, size_t length);
int anpm_race_seal(void *reader);
int anpm_race_ask(void *reader, const char *prompt, size_t length, char **result);
void anpm_race_free_text(char *text);
void anpm_race_delete(void *reader);
const char *anpm_race_error(void);
/* Research/teaching preview of a proposed language bank using the same C++ executor. */
int anpm_race_preview(const char *model, size_t model_length, const char *prompt,
                      size_t prompt_length, char **result);
#ifdef __cplusplus
}
#endif
