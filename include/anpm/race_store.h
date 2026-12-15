#ifndef ANPM_RACE_STORE_H
#define ANPM_RACE_STORE_H
#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif

typedef struct anpm_race_store anpm_race_store;
typedef struct {
    uint64_t builds, requests, records, index_bytes, payload_bytes, extensions;
    uint64_t reader_available, extensions_rejected;
} anpm_race_store_stats;

/* One store per serving instance. A request pins one immutable generation until return.
   The caller may query concurrently, and must wait for outstanding calls before close. */
anpm_race_store *anpm_race_store_open(const char *checkpoint_dir);
int anpm_race_store_ask(anpm_race_store *, const char *prompt, size_t length, char **answer);
anpm_race_store_stats anpm_race_store_measure(anpm_race_store *);
const char *anpm_race_store_error(void);
void anpm_race_store_close(anpm_race_store *);
/* Verify the saved lesson, replay its source and atomically checkpoint its language and typed link.
 */
int anpm_race_publish_lesson(const char *directory, const char *delta_json,
                             const char *evidence_json, const char *source, char *digest,
                             size_t capacity);
#ifdef __cplusplus
}
#endif
#endif
