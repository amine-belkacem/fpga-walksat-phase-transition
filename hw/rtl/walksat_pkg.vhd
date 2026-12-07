-- Sizes and encodings shared by the WalkSAT walker (docs/microarchitecture.md).
--
-- Literal index: variable v (1..n) gives 2(v-1) for +v and 2(v-1)+1 for -v,
-- so the opposite literal is the same index with bit 0 inverted.

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

package walksat_pkg is
    constant N_MAX : natural := 256;   -- variables
    constant M_MAX : natural := 1280;  -- clauses

    constant VAR_W    : natural := 8;   -- variable index 0..255 (= v - 1)
    constant LIT_W    : natural := 9;   -- literal index 0..511
    constant CLAUSE_W : natural := 11;  -- clause index 0..1279, also counts up to 1280
    constant OCC_W    : natural := 12;  -- position in an occurrence list, 0..3840
    constant NT_W     : natural := 2;   -- number of true literals, 0..3

    constant CLAUSE_WORD_W : natural := 3 * LIT_W;  -- three literals: lit0 in the low bits
    constant RANGE_WORD_W  : natural := 2 * OCC_W;  -- start in the low bits, end in the high bits

    -- Memory selector of the loading interface.
    constant SEL_CLAUSE : std_logic_vector(1 downto 0) := "00";
    constant SEL_RANGE  : std_logic_vector(1 downto 0) := "01";
    constant SEL_OCC    : std_logic_vector(1 downto 0) := "10";

    subtype lit_t is unsigned(LIT_W - 1 downto 0);
    subtype clause_t is unsigned(CLAUSE_W - 1 downto 0);
    subtype occ_t is unsigned(OCC_W - 1 downto 0);

    type lit3_t is array (0 to 2) of lit_t;
    type occ3_t is array (0 to 2) of occ_t;
    type count3_t is array (0 to 2) of unsigned(OCC_W - 1 downto 0);

    -- (r * count) >> 32, the multiply-and-shift used for every random choice.
    function scale(r : unsigned(31 downto 0); count : unsigned) return unsigned;
end package walksat_pkg;

package body walksat_pkg is
    function scale(r : unsigned(31 downto 0); count : unsigned) return unsigned is
        variable product : unsigned(31 + count'length downto 0);
    begin
        product := r * count;
        return product(product'high downto 32);
    end function;
end package body walksat_pkg;
