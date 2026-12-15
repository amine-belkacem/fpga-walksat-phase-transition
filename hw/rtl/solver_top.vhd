-- Portfolio of K independent walkers on the same instance.
--
-- All walkers load the same instance and start in the same cycle, each with
-- its own seed: seed_k = seed + k * 0x9E3779B9 (mod 2^32). The first walker
-- to reach a solution wins; if two finish in the same cycle the lower index
-- wins. Because they start together and count cycles the same way, "first"
-- simply means "fewest cycles", which is what the software comparison uses.
--
-- When the result is known, every walker is aborted (back to IDLE, registers
-- kept): the losers would otherwise keep reading the memories while the next
-- instance is loaded. The first version of this file forgot it, and the
-- testbench caught it on the second instance with K = 2.
--
-- Version 1: every walker has its own copy of every memory. Sharing the
-- read-only memories between pairs is a later optimization, measured against
-- this baseline.

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

use work.walksat_pkg.all;

entity solver_top is
    generic (
        K : positive := 4
    );
    port (
        clk : in std_logic;
        rst : in std_logic;

        load_we   : in std_logic;
        load_sel  : in std_logic_vector(1 downto 0);
        load_addr : in unsigned(OCC_W - 1 downto 0);
        load_data : in std_logic_vector(CLAUSE_WORD_W - 1 downto 0);

        num_vars    : in unsigned(VAR_W downto 0);
        num_clauses : in unsigned(CLAUSE_W - 1 downto 0);
        seed        : in std_logic_vector(31 downto 0);
        p_threshold : in unsigned(32 downto 0);
        max_flips   : in unsigned(31 downto 0);
        start       : in std_logic;

        busy       : out std_logic;
        done       : out std_logic;
        solved     : out std_logic;
        winner     : out unsigned(7 downto 0);       -- index of the walker reported
        flips      : out unsigned(31 downto 0);      -- of that walker
        cycles     : out unsigned(47 downto 0);      -- of that walker (start to its end)
        assignment : out std_logic_vector(N_MAX - 1 downto 0)
    );
end entity solver_top;

architecture rtl of solver_top is
    constant SEED_STEP : unsigned(31 downto 0) := x"9E3779B9";

    type slv32_array is array (0 to K - 1) of std_logic_vector(31 downto 0);
    type u32_array is array (0 to K - 1) of unsigned(31 downto 0);
    type u48_array is array (0 to K - 1) of unsigned(47 downto 0);
    type assign_array is array (0 to K - 1) of std_logic_vector(N_MAX - 1 downto 0);

    signal seeds       : slv32_array;
    signal w_done      : std_logic_vector(K - 1 downto 0);
    signal w_solved    : std_logic_vector(K - 1 downto 0);
    signal w_busy      : std_logic_vector(K - 1 downto 0);
    signal w_flips     : u32_array;
    signal w_cycles    : u48_array;
    signal w_assign    : assign_array;

    signal running     : std_logic := '0';
    signal finished    : std_logic := '0';
    signal win         : natural range 0 to K - 1 := 0;
    signal win_solved  : std_logic := '0';
    signal stop_all    : std_logic := '0';  -- one-cycle pulse: abort every walker
begin
    walkers : for i in 0 to K - 1 generate
        -- (Loop index named i: VHDL is case-insensitive, so k would hide the generic K.)
        seeds(i) <= std_logic_vector(unsigned(seed) + resize(SEED_STEP * to_unsigned(i, 32), 32));

        w : entity work.walker
            port map (
                clk => clk, rst => rst,
                load_we => load_we, load_sel => load_sel, load_addr => load_addr, load_data => load_data,
                num_vars => num_vars, num_clauses => num_clauses, seed => seeds(i),
                p_threshold => p_threshold, max_flips => max_flips, start => start, abort => stop_all,
                busy => w_busy(i), done => w_done(i), solved => w_solved(i),
                flips => w_flips(i), cycles => w_cycles(i),
                flip_valid => open, flip_var => open, init_end => open, step_end => open,
                assignment => w_assign(i));
    end generate;

    -- Arbiter: latch the first solved walker (lowest index on a tie); if no
    -- walker solves, report when all have stopped, choosing walker 0.
    arbiter : process (clk)
        variable found : boolean;
    begin
        if rising_edge(clk) then
            stop_all <= '0';
            if rst = '1' then
                running <= '0';
                finished <= '0';
                win <= 0;
                win_solved <= '0';
            elsif start = '1' then
                running <= '1';
                finished <= '0';
                win_solved <= '0';
            elsif running = '1' then
                found := false;
                for i in 0 to K - 1 loop
                    if not found and w_done(i) = '1' and w_solved(i) = '1' then
                        found := true;
                        win <= i;
                    end if;
                end loop;
                if found then
                    win_solved <= '1';
                    running <= '0';
                    finished <= '1';
                    stop_all <= '1';
                elsif w_done = (w_done'range => '1') then
                    win <= 0;
                    running <= '0';
                    finished <= '1';
                    stop_all <= '1';
                end if;
            end if;
        end if;
    end process;

    busy <= running;
    done <= finished;
    solved <= win_solved;
    winner <= to_unsigned(win, 8);
    flips <= w_flips(win);
    cycles <= w_cycles(win);
    assignment <= w_assign(win);
end architecture rtl;
