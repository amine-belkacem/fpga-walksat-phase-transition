/*
 * WalkSAT (SKC variant), optimized C implementation. See walksat.h and the
 * specification in satkit/walksat.py.
 *
 * Literal indexing: variable v (1-based) has literal index 2(v-1) for +v and
 * 2(v-1)+1 for -v, so the opposite literal is index ^ 1.
 */
#ifndef _WIN32
/* -std=c11 is strict ISO C: without this, glibc hides clock_gettime and
 * CLOCK_MONOTONIC. Must come before any system header. */
#define _POSIX_C_SOURCE 199309L
#endif
#include "walksat.h"

#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#include <windows.h>
static double now_seconds(void) {
    LARGE_INTEGER frequency, counter;
    QueryPerformanceFrequency(&frequency);
    QueryPerformanceCounter(&counter);
    return (double)counter.QuadPart / (double)frequency.QuadPart;
}
#else
#include <time.h>
static double now_seconds(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (double)ts.tv_sec + 1e-9 * (double)ts.tv_nsec;
}
#endif

#define SAFE_SEED 0x2545F491u

static inline uint32_t xorshift32(uint32_t *state) {
    uint32_t x = *state;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    *state = x;
    return x;
}

/* (r * count) >> 32: maps a 32-bit draw to [0, count) without a modulo. */
static inline uint32_t scale(uint32_t r, uint32_t count) {
    return (uint32_t)(((uint64_t)r * count) >> 32);
}

static inline int32_t lit_index(int32_t literal) {
    return literal > 0 ? 2 * (literal - 1) : 2 * (-literal - 1) + 1;
}

typedef struct {
    int32_t *occ_start; /* 2n + 1 entries */
    int32_t *occ;       /* clause ids, grouped by literal, increasing order */
    uint8_t *value;     /* value[v - 1] */
    int32_t *num_true;  /* per clause */
    int32_t *unsat;     /* list of false clauses */
    int32_t *pos;       /* position of a clause in unsat, -1 if absent */
    int32_t *breaks;    /* scratch, longest clause */
    int32_t *cand;      /* scratch, longest clause */
    int32_t n_unsat;
} Solver;

static void free_solver(Solver *s) {
    free(s->occ_start);
    free(s->occ);
    free(s->value);
    free(s->num_true);
    free(s->unsat);
    free(s->pos);
    free(s->breaks);
    free(s->cand);
}

static inline void remove_unsat(Solver *s, int32_t c) {
    int32_t last = s->unsat[--s->n_unsat];
    if (last != c) {
        s->unsat[s->pos[c]] = last;
        s->pos[last] = s->pos[c];
    }
    s->pos[c] = -1;
}

static inline void add_unsat(Solver *s, int32_t c) {
    s->pos[c] = s->n_unsat;
    s->unsat[s->n_unsat++] = c;
}

/* Flips v. Returns the number of occurrences walked and, through *removals,
 * how many clauses left the false list: both feed the cycle model. */
static inline int32_t flip(Solver *s, int32_t v, int32_t *removals) {
    s->value[v - 1] ^= 1u;
    int32_t new_true = s->value[v - 1] ? 2 * (v - 1) : 2 * (v - 1) + 1;
    int32_t new_false = new_true ^ 1;
    int32_t removed = 0;
    for (int32_t i = s->occ_start[new_true]; i < s->occ_start[new_true + 1]; ++i) {
        int32_t c = s->occ[i];
        if (++s->num_true[c] == 1) {
            remove_unsat(s, c);
            ++removed;
        }
    }
    for (int32_t i = s->occ_start[new_false]; i < s->occ_start[new_false + 1]; ++i) {
        int32_t c = s->occ[i];
        if (--s->num_true[c] == 0) add_unsat(s, c);
    }
    *removals = removed;
    return (s->occ_start[new_true + 1] - s->occ_start[new_true]) +
           (s->occ_start[new_false + 1] - s->occ_start[new_false]);
}

/* Builds the occurrence lists and checks the input; this is the "load" phase. */
static int build(Solver *s, const int32_t *lits, const int32_t *clause_start,
                 int32_t n, int32_t m, int32_t *max_len) {
    int32_t total = clause_start[m];
    *max_len = 0;
    for (int32_t c = 0; c < m; ++c) {
        int32_t len = clause_start[c + 1] - clause_start[c];
        if (len <= 0) return WALKSAT_ERR_ARGUMENT;
        if (len > *max_len) *max_len = len;
    }

    s->occ_start = calloc((size_t)2 * n + 1, sizeof(int32_t));
    s->occ = malloc((size_t)(total > 0 ? total : 1) * sizeof(int32_t));
    s->value = malloc((size_t)(n > 0 ? n : 1));
    s->num_true = malloc((size_t)(m > 0 ? m : 1) * sizeof(int32_t));
    s->unsat = malloc((size_t)(m > 0 ? m : 1) * sizeof(int32_t));
    s->pos = malloc((size_t)(m > 0 ? m : 1) * sizeof(int32_t));
    s->breaks = malloc((size_t)(*max_len > 0 ? *max_len : 1) * sizeof(int32_t));
    s->cand = malloc((size_t)(*max_len > 0 ? *max_len : 1) * sizeof(int32_t));
    if (!s->occ_start || !s->occ || !s->value || !s->num_true || !s->unsat ||
        !s->pos || !s->breaks || !s->cand)
        return WALKSAT_ERR_MEMORY;

    /* Counting sort by literal keeps clause ids increasing inside each list. */
    for (int32_t i = 0; i < total; ++i) {
        int32_t lit = lits[i];
        if (lit == 0 || lit > n || lit < -n) return WALKSAT_ERR_ARGUMENT;
        s->occ_start[lit_index(lit) + 1]++;
    }
    for (int32_t l = 0; l < 2 * n; ++l) s->occ_start[l + 1] += s->occ_start[l];
    int32_t *fill = malloc((size_t)(n > 0 ? 2 * n : 1) * sizeof(int32_t));
    if (!fill) return WALKSAT_ERR_MEMORY;
    memcpy(fill, s->occ_start, (size_t)2 * n * sizeof(int32_t));
    for (int32_t c = 0; c < m; ++c) {
        for (int32_t i = clause_start[c]; i < clause_start[c + 1]; ++i) {
            int32_t var = abs(lits[i]);
            for (int32_t j = clause_start[c]; j < i; ++j)
                if (abs(lits[j]) == var) {
                    free(fill);
                    return WALKSAT_ERR_REPEATED;
                }
            s->occ[fill[lit_index(lits[i])]++] = c;
        }
    }
    free(fill);
    return 0;
}

/* Cycle costs of the version-1 walker, docs/microarchitecture.md. */
#define HW_FIXED_STEP_CYCLES 7  /* PICK, CLAUSE, RANGES, BREAK fill (2), CHOOSE, FLIP_RANGE */
#define HW_CYCLES_PER_OCCURRENCE 3
#define HW_CYCLES_PER_REMOVAL 1
#define HW_MAX_VARS 256
#define HW_MAX_CLAUSES 1280

/*
 * The search itself, shared by the software solver and the cycle model. With
 * `model` a compile-time constant, the compiler emits two specialized copies:
 * the timed software path carries no cycle bookkeeping at all.
 */
static inline int solve_impl(const int32_t *lits, const int32_t *clause_start,
                             int32_t num_vars, int32_t num_clauses,
                             uint32_t seed, uint64_t max_flips, uint64_t p_threshold,
                             uint8_t *values_out, int32_t *trace_out,
                             uint64_t *flips_out, double *seconds_out,
                             const int model, uint64_t *search_cycles_out,
                             uint32_t *step_cycles_out) {
    if (!lits || !clause_start || num_vars < 0 || num_clauses < 0 || !values_out ||
        !flips_out || !seconds_out || p_threshold > (1ull << 32))
        return WALKSAT_ERR_ARGUMENT;
    if (model) {
        if (!search_cycles_out || num_vars > HW_MAX_VARS || num_clauses > HW_MAX_CLAUSES)
            return WALKSAT_ERR_ARGUMENT;
        for (int32_t c = 0; c < num_clauses; ++c)
            if (clause_start[c + 1] - clause_start[c] != 3) return WALKSAT_ERR_NOT_3SAT;
    }

    Solver s;
    memset(&s, 0, sizeof s);
    int32_t max_len = 0;
    int status = build(&s, lits, clause_start, num_vars, num_clauses, &max_len);
    if (status != 0) {
        free_solver(&s);
        return status;
    }

    double start = now_seconds();
    uint32_t rng = seed != 0 ? seed : SAFE_SEED;

    for (int32_t v = 0; v < num_vars; ++v) s.value[v] = (uint8_t)(xorshift32(&rng) >> 31);

    s.n_unsat = 0;
    for (int32_t c = 0; c < num_clauses; ++c) {
        int32_t count = 0;
        for (int32_t i = clause_start[c]; i < clause_start[c + 1]; ++i) {
            int32_t lit = lits[i];
            uint8_t val = s.value[abs(lit) - 1];
            count += lit > 0 ? val : !val;
        }
        s.num_true[c] = count;
        s.pos[c] = -1;
        if (count == 0) add_unsat(&s, c);
    }

    uint64_t flips = 0;
    uint64_t search_cycles = 0;
    while (s.n_unsat > 0 && flips < max_flips) {
        uint32_t r_clause = xorshift32(&rng);
        uint32_t r_noise = xorshift32(&rng);
        uint32_t r_choice = xorshift32(&rng);

        int32_t c = s.unsat[scale(r_clause, (uint32_t)s.n_unsat)];
        const int32_t *clause = lits + clause_start[c];
        int32_t len = clause_start[c + 1] - clause_start[c];

        /* break of each literal: its variable's true literal is the opposite one. */
        int32_t best = INT32_MAX;
        int32_t longest = 0; /* max(L0, L1, L2): the break units run in parallel */
        for (int32_t j = 0; j < len; ++j) {
            int32_t true_lit = lit_index(clause[j]) ^ 1;
            if (model) {
                int32_t length = s.occ_start[true_lit + 1] - s.occ_start[true_lit];
                if (length > longest) longest = length;
            }
            int32_t b = 0;
            for (int32_t i = s.occ_start[true_lit]; i < s.occ_start[true_lit + 1]; ++i)
                b += s.num_true[s.occ[i]] == 1;
            s.breaks[j] = b;
            if (b < best) best = b;
        }

        int32_t position;
        if (best != 0 && (uint64_t)r_noise < p_threshold) {
            position = (int32_t)scale(r_choice, (uint32_t)len);
        } else {
            /* freebies when best == 0, otherwise greedy: same tie rule. */
            int32_t n_cand = 0;
            for (int32_t j = 0; j < len; ++j)
                if (s.breaks[j] == best) s.cand[n_cand++] = j;
            position = s.cand[scale(r_choice, (uint32_t)n_cand)];
        }

        int32_t v = abs(clause[position]);
        int32_t removals = 0;
        int32_t occurrences = flip(&s, v, &removals);
        if (model) {
            uint32_t cost = (uint32_t)(HW_FIXED_STEP_CYCLES + longest +
                                       HW_CYCLES_PER_OCCURRENCE * occurrences +
                                       HW_CYCLES_PER_REMOVAL * removals);
            search_cycles += cost;
            if (step_cycles_out) step_cycles_out[flips] = cost;
        }
        if (trace_out) trace_out[flips] = v;
        ++flips;
    }

    *seconds_out = now_seconds() - start;
    *flips_out = flips;
    if (model) *search_cycles_out = search_cycles;
    memcpy(values_out, s.value, (size_t)num_vars);
    status = s.n_unsat == 0 ? WALKSAT_SOLVED : WALKSAT_NOT_SOLVED;
    free_solver(&s);
    return status;
}

int walksat_solve(const int32_t *lits, const int32_t *clause_start,
                  int32_t num_vars, int32_t num_clauses,
                  uint32_t seed, uint64_t max_flips, uint64_t p_threshold,
                  uint8_t *values_out, int32_t *trace_out,
                  uint64_t *flips_out, double *seconds_out) {
    return solve_impl(lits, clause_start, num_vars, num_clauses, seed, max_flips,
                      p_threshold, values_out, trace_out, flips_out, seconds_out,
                      0, NULL, NULL);
}

int hwmodel_solve(const int32_t *lits, const int32_t *clause_start,
                  int32_t num_vars, int32_t num_clauses,
                  uint32_t seed, uint64_t max_flips, uint64_t p_threshold,
                  uint8_t *values_out, int32_t *trace_out,
                  uint64_t *flips_out, uint64_t *search_cycles_out,
                  uint32_t *step_cycles_out) {
    double unused_seconds = 0.0;
    return solve_impl(lits, clause_start, num_vars, num_clauses, seed, max_flips,
                      p_threshold, values_out, trace_out, flips_out, &unused_seconds,
                      1, search_cycles_out, step_cycles_out);
}
