#pragma once
#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif
// The host provides a metered structured teacher. Its reply contains one field
// per line in the insertion order of the requested field specification.
typedef int (*anpm_race_teacher_call)(void *context, const char *label,
                                      const char *policy,
                                      const char *input_json,
                                      const char *fields_json, char *reply,
                                      size_t capacity);
// Returns 0 for a verified candidate, 1 for withheld evidence and 2 on API or
// transport failure.
int anpm_race_teach_report(const char *question, const char *passage,
                           const char *visible_reply,
                           anpm_race_teacher_call call, void *context,
                           char *result, size_t capacity);
// Reproduce the frozen experimental policy with optional teacher paraphrases.
int anpm_race_research_report(const char *question, const char *passage,
                              const char *visible_reply,
                              anpm_race_teacher_call call, void *context,
                              char *result, size_t capacity);
#ifdef __cplusplus
}
#endif
