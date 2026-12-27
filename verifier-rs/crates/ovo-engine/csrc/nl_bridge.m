#import <Foundation/Foundation.h>
#import <NaturalLanguage/NaturalLanguage.h>
#include <pthread.h>
#include <string.h>
#include <math.h>

static pthread_mutex_t g_nl_mutex = PTHREAD_MUTEX_INITIALIZER;
static NLEmbedding *g_zh_word_emb = nil;
static NLEmbedding *g_en_word_emb = nil;
static int g_nl_init_done = 0;

static void ensure_nl_initialized(void) {
    if (!g_nl_init_done) {
        g_zh_word_emb = [NLEmbedding wordEmbeddingForLanguage:NLLanguageSimplifiedChinese];
        g_en_word_emb = [NLEmbedding wordEmbeddingForLanguage:NLLanguageEnglish];
        g_nl_init_done = 1;
    }
}

int ovo_nl_is_available(void) {
    int avail = 0;
    pthread_mutex_lock(&g_nl_mutex);
    @autoreleasepool {
        ensure_nl_initialized();
        avail = (g_zh_word_emb != nil) ? 1 : 0;
    }
    pthread_mutex_unlock(&g_nl_mutex);
    return avail;
}

// Segment UTF-8 text into morphological Chinese/English words using NLTokenizer,
// writing newline-separated tokens into `out_buf` (up to `out_cap` bytes).
// Returns number of bytes written, or -1 on error.
int ovo_nl_segment_words(const char *utf8_ptr, size_t utf8_len, char *out_buf, size_t out_cap) {
    if (!utf8_ptr || !out_buf || out_cap == 0) {
        return -1;
    }
    if (utf8_len == 0) {
        return 0;
    }
    int written = 0;
    @autoreleasepool {
        NSString *text = [[NSString alloc] initWithBytes:utf8_ptr
                                                  length:utf8_len
                                                encoding:NSUTF8StringEncoding];
        if (!text) {
            return -1;
        }
        NLTokenizer *tokenizer = [[NLTokenizer alloc] initWithUnit:NLTokenUnitWord];
        tokenizer.string = text;
        __block size_t pos = 0;
        [tokenizer enumerateTokensInRange:NSMakeRange(0, text.length)
                               usingBlock:^(NSRange tokenRange, NLTokenizerAttributes flags, BOOL *stop) {
            (void)flags;
            NSString *tok = [[text substringWithRange:tokenRange] lowercaseString];
            const char *cstr = [tok UTF8String];
            if (cstr) {
                size_t len = strlen(cstr);
                if (len > 0 && pos + len + 1 < out_cap) {
                    memcpy(out_buf + pos, cstr, len);
                    pos += len;
                    out_buf[pos++] = '\n';
                } else if (pos + len + 1 >= out_cap) {
                    *stop = YES;
                }
            }
        }];
        written = (int)pos;
    }
    return written;
}

// Lookup 300-dim pretrained neural word vector in Simplified Chinese (`lang_id == 0`)
// or English (`lang_id == 1`). Returns 1 if found and L2-normalizes `out_300`, 0 if OOV.
int ovo_nl_word_vector_300(const char *utf8_ptr, size_t utf8_len, int lang_id, float *out_300) {
    if (!utf8_ptr || utf8_len == 0 || !out_300) {
        return 0;
    }
    int found = 0;
    pthread_mutex_lock(&g_nl_mutex);
    @autoreleasepool {
        ensure_nl_initialized();
        NLEmbedding *emb = (lang_id == 0) ? g_zh_word_emb : g_en_word_emb;
        if (emb != nil && emb.dimension == 300) {
            NSString *word = [[NSString alloc] initWithBytes:utf8_ptr
                                                      length:utf8_len
                                                    encoding:NSUTF8StringEncoding];
            if (word != nil) {
                NSArray<NSNumber *> *vec = [emb vectorForString:word];
                if (vec != nil && vec.count == 300) {
                    double norm_sq = 0.0;
                    for (NSUInteger i = 0; i < 300; i++) {
                        double v = vec[i].doubleValue;
                        out_300[i] = (float)v;
                        norm_sq += v * v;
                    }
                    float inv = (norm_sq > 1e-12) ? (float)(1.0 / sqrt(norm_sq)) : 0.0f;
                    for (int i = 0; i < 300; i++) {
                        out_300[i] *= inv;
                    }
                    found = 1;
                }
            }
        }
    }
    pthread_mutex_unlock(&g_nl_mutex);
    return found;
}
