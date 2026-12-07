-- xorshift32 pseudo-random generator (Marsaglia 2003, shifts 13 / 17 / 5).
--
-- One new 32-bit value per enabled clock cycle. Each walker of the solver gets
-- its own instance with its own seed. The C model uses the same three lines,
-- which is what makes bit-exact comparison between RTL and model possible.
--
-- The all-zero state is a fixed point of xorshift (0 stays 0 forever), so a
-- zero seed is replaced by SAFE_SEED instead of silently freezing the walker.
--
-- rnd_next is what the software's next() returns: the walker uses it in the
-- same cycle it asserts en, so one draw costs one cycle and no latency.

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity xorshift32 is
    generic (
        SAFE_SEED : std_logic_vector(31 downto 0) := x"2545F491"
    );
    port (
        clk     : in  std_logic;
        rst     : in  std_logic;                      -- synchronous, active high
        load    : in  std_logic;                      -- load seed_in (priority over en)
        en      : in  std_logic;                      -- advance one step
        seed_in : in  std_logic_vector(31 downto 0);
        rnd      : out std_logic_vector(31 downto 0);  -- current state
        rnd_next : out std_logic_vector(31 downto 0)   -- next state, combinational:
                                                       -- the value next() returns when en = '1'
    );
end entity xorshift32;

architecture rtl of xorshift32 is
    signal state : unsigned(31 downto 0) := unsigned(SAFE_SEED);

    function next_state(x : unsigned(31 downto 0)) return unsigned is
        variable s : unsigned(31 downto 0);
    begin
        s := x xor shift_left(x, 13);
        s := s xor shift_right(s, 17);
        s := s xor shift_left(s, 5);
        return s;
    end function;
begin
    process (clk)
    begin
        if rising_edge(clk) then
            if rst = '1' then
                state <= unsigned(SAFE_SEED);
            elsif load = '1' then
                if unsigned(seed_in) = 0 then
                    state <= unsigned(SAFE_SEED);
                else
                    state <= unsigned(seed_in);
                end if;
            elsif en = '1' then
                state <= next_state(state);
            end if;
        end if;
    end process;

    rnd      <= std_logic_vector(state);
    rnd_next <= std_logic_vector(next_state(state));
end architecture rtl;
