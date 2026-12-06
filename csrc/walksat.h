/*
 * WalkSAT (SKC variant), optimized C implementation.
 *
 * It follows satkit/walksat.py step for step (same xorshift32 stream, same
 * three draws per flip, same tie-breaking, same update order), so that for a
 * given seed both produce the same sequence of flipped variables. The tests
 * check that on hundreds of instances.
 */
#ifndef WALKSAT_H
#define WALKSAT_H

#include <stdint.h>

#ifdef _WIN32
#define WALKSAT_API __declspec(dllexport)
#else
#define WALKSAT_API __attribute__((visibility("default")))
#endif

/* Return codes of walksat_solve and hwmodel_solve. */
#define WALKSAT_SOLVED          1
#define WALKSAT_NOT_SOLVED      0
#define WALKSAT_ERR_ARGUMENT  (-1)
#define WALKSAT_ERR_MEMORY    (-2)
#define WALKSAT_ERR_REPEATED  (-3) /* a clause repeats a variable */
#define WALKSAT_ERR_NOT_3SAT  (-4) /* cycle model: a clause is not 3 literals */

/*
 * Formula in compressed form: the literals of clause c are
 * lits[clause_start[c]] .. lits[clause_start[c + 1] - 1], DIMACS signs.
 *
 * p_threshold: random walk when r_noise < p_threshold (0 .. 2^32).
 * values_out:  num_vars bytes, 0/1, value of variable v at index v - 1.
 * trace_out:   NULL, or room for max_flips variables (flipped variable ids).
 * seconds_out: wall time of the search itself (initial assignment, initial
 *              bookkeeping and flips), not of building the occurrence lists,
 *              which plays the role of loading the instance into hardware.
 */
WALKSAT_API int walksat_solve(const int32_t *lits, const int32_t *clause_start,
                              int32_t num_vars, int32_t num_clauses,
                              uint32_t seed, uint64_t max_flips,
                              uint64_t p_threshold,
                              uint8_t *values_out, int32_t *trace_out,
                              uint64_t *flips_out, double *seconds_out);

/*
 * Cycle-exact model of the version-1 hardware walker (docs/microarchitecture.md).
 * Same search as walksat_solve, flip for flip; in addition it returns the
 * cycles of the search (initialization and loading excluded, see
 * satkit/hwmodel.py for those) and, if step_cycles_out is not NULL, room for
 * max_flips values, the cost of each flip. 3-SAT only, n <= 256, m <= 1280.
 */
WALKSAT_API int hwmodel_solve(const int32_t *lits, const int32_t *clause_start,
                              int32_t num_vars, int32_t num_clauses,
                              uint32_t seed, uint64_t max_flips,
                              uint64_t p_threshold,
                              uint8_t *values_out, int32_t *trace_out,
                              uint64_t *flips_out, uint64_t *search_cycles_out,
                              uint32_t *step_cycles_out);

#endif
