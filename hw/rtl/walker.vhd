-- One WalkSAT walker, version 1 (docs/microarchitecture.md).
--
-- Cycle by cycle it must do what csrc/walksat.c (model mode) counts:
--   init  = n (ASSIGN) + m + 1 (COUNT)
--   step  = 7 + max(L0, L1, L2) + 3 * occurrences + removals
-- and flip the same variables as satkit/walksat.py. The testbench checks both.
--
-- Two-process style: comb computes the next register values and every memory
-- command from the current registers and the RAM outputs; seq only registers.
-- One pass of comb is one clock cycle, which keeps the cycle count readable.

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

use work.walksat_pkg.all;

entity walker is
    port (
        clk : in std_logic;
        rst : in std_logic;  -- synchronous, active high

        -- Loading the read-only memories (all copies written at once).
        load_we   : in std_logic;
        load_sel  : in std_logic_vector(1 downto 0);  -- SEL_CLAUSE / SEL_RANGE / SEL_OCC
        load_addr : in unsigned(OCC_W - 1 downto 0);
        load_data : in std_logic_vector(CLAUSE_WORD_W - 1 downto 0);

        -- Run parameters, sampled on start.
        num_vars    : in unsigned(VAR_W downto 0);        -- 1 .. 256
        num_clauses : in unsigned(CLAUSE_W - 1 downto 0); -- 1 .. 1280
        seed        : in std_logic_vector(31 downto 0);
        p_threshold : in unsigned(32 downto 0);           -- random walk iff r_noise < p_threshold
        max_flips   : in unsigned(31 downto 0);
        start       : in std_logic;
        abort       : in std_logic := '0';            -- back to IDLE now, registers kept

        busy   : out std_logic;
        done   : out std_logic;
        solved : out std_logic;
        flips  : out unsigned(31 downto 0);
        cycles : out unsigned(47 downto 0);               -- cycles spent outside IDLE/DONE

        -- Observation for the testbench (and later for the multi-walker top).
        flip_valid : out std_logic;                       -- one pulse per flip
        flip_var   : out unsigned(VAR_W downto 0);        -- flipped variable, 1-based
        init_end   : out std_logic;                       -- last cycle of COUNT
        step_end   : out std_logic;                       -- last cycle of each flip
        assignment : out std_logic_vector(N_MAX - 1 downto 0)  -- bit v-1 = value of v
    );
end entity walker;

architecture rtl of walker is
    type state_t is (S_IDLE, S_ASSIGN, S_COUNT, S_PICK, S_CLAUSE, S_RANGES, S_BREAK,
                     S_CHOOSE, S_FLIP_RANGE, S_FLIP, S_DONE);
    type micro_t is (U_A, U_B, U_C, U_D);  -- per-occurrence sequence of the flip loop

    type regs_t is record
        state     : state_t;
        cnt       : unsigned(OCC_W downto 0);  -- ASSIGN / COUNT / BREAK cycle counter
        n_vars    : unsigned(VAR_W downto 0);
        m_clauses : unsigned(CLAUSE_W - 1 downto 0);
        p_thr     : unsigned(32 downto 0);
        max_fl    : unsigned(31 downto 0);
        value     : std_logic_vector(N_MAX - 1 downto 0);
        n_unsat   : unsigned(CLAUSE_W - 1 downto 0);
        flips     : unsigned(31 downto 0);
        cycles    : unsigned(47 downto 0);
        r_noise   : unsigned(31 downto 0);
        r_choice  : unsigned(31 downto 0);
        lits      : lit3_t;
        -- break phase
        br_start  : occ3_t;
        br_len    : occ3_t;
        max_len   : occ_t;
        s1        : std_logic_vector(2 downto 0);  -- occ_list read in flight
        s2        : std_logic_vector(2 downto 0);  -- num_true read in flight
        breaks    : occ3_t;
        -- Precomputed during BREAK from the draws, so CHOOSE stays shallow
        -- (CHOOSE was the critical path of the first synthesis, 67.6 MHz).
        walk      : std_logic;              -- r_noise < p_threshold
        pick2     : unsigned(1 downto 0);   -- (r_choice * 2) >> 32
        pick3     : unsigned(1 downto 0);   -- (r_choice * 3) >> 32
        -- flip phase
        pos       : natural range 0 to 2;
        new_true  : lit_t;
        fl_list   : std_logic;                     -- '0': new-true list, '1': new-false list
        fl_first  : std_logic;                     -- first FLIP cycle: range data on the RAM output
        fl_start  : occ_t;                         -- start of the list being walked
        fl_len    : occ_t;
        fl_k      : occ_t;
        micro     : micro_t;
        c         : clause_t;
        solved    : std_logic;
    end record;

    constant REGS_RESET : regs_t := (
        state => S_IDLE, cnt => (others => '0'), n_vars => (others => '0'),
        m_clauses => (others => '0'), p_thr => (others => '0'), max_fl => (others => '0'),
        value => (others => '0'), n_unsat => (others => '0'), flips => (others => '0'),
        cycles => (others => '0'), r_noise => (others => '0'), r_choice => (others => '0'),
        lits => (others => (others => '0')), br_start => (others => (others => '0')),
        br_len => (others => (others => '0')), max_len => (others => '0'),
        s1 => (others => '0'), s2 => (others => '0'), breaks => (others => (others => '0')),
        walk => '0', pick2 => (others => '0'), pick3 => (others => '0'),
        pos => 0, new_true => (others => '0'), fl_list => '0', fl_first => '0',
        fl_start => (others => '0'), fl_len => (others => '0'), fl_k => (others => '0'),
        micro => U_A, c => (others => '0'), solved => '0');

    signal r, rin : regs_t;

    -- RNG
    signal rng_load, rng_en : std_logic;
    signal rng_next_slv     : std_logic_vector(31 downto 0);

    -- clause_mem
    signal clause_we    : std_logic;
    signal clause_waddr : clause_t;
    signal clause_raddr : clause_t;
    signal clause_rdata : std_logic_vector(CLAUSE_WORD_W - 1 downto 0);

    -- occ_range x3, occ_list x3, num_true x3
    type range_rdata_t is array (0 to 2) of std_logic_vector(RANGE_WORD_W - 1 downto 0);
    type occ_rdata_t is array (0 to 2) of std_logic_vector(CLAUSE_W - 1 downto 0);
    type nt_rdata_t is array (0 to 2) of std_logic_vector(NT_W - 1 downto 0);
    type lit_addr3_t is array (0 to 2) of lit_t;
    type clause_addr3_t is array (0 to 2) of clause_t;

    signal range_we    : std_logic;
    signal range_raddr : lit_addr3_t;
    signal range_rdata : range_rdata_t;
    signal occ_we      : std_logic;
    signal occ_raddr   : occ3_t;
    signal occ_rdata   : occ_rdata_t;
    signal nt_we       : std_logic;
    signal nt_waddr    : clause_t;
    signal nt_wdata    : std_logic_vector(NT_W - 1 downto 0);
    signal nt_raddr    : clause_addr3_t;
    signal nt_rdata    : nt_rdata_t;

    -- unsat_list, pos_mem
    signal unsat_we    : std_logic;
    signal unsat_waddr : clause_t;
    signal unsat_wdata : std_logic_vector(CLAUSE_W - 1 downto 0);
    signal unsat_raddr : clause_t;
    signal unsat_rdata : std_logic_vector(CLAUSE_W - 1 downto 0);
    signal pos_we      : std_logic;
    signal pos_waddr   : clause_t;
    signal pos_wdata   : std_logic_vector(CLAUSE_W - 1 downto 0);
    signal pos_raddr   : clause_t;
    signal pos_rdata   : std_logic_vector(CLAUSE_W - 1 downto 0);

    -- Pulses (combinational, decided in the same cycle as the state they mark)
    signal flip_valid_c, init_end_c, step_end_c : std_logic;

    function lit_of(word : std_logic_vector; j : natural) return lit_t is
    begin
        return unsigned(word(LIT_W * (j + 1) - 1 downto LIT_W * j));
    end function;

    function lit_true(value : std_logic_vector; lit : lit_t) return std_logic is
    begin
        -- bit 0 of the literal index is the sign: '1' means negated.
        return value(to_integer(lit(LIT_W - 1 downto 1))) xor lit(0);
    end function;
begin
    rng : entity work.xorshift32
        port map (clk => clk, rst => rst, load => rng_load, en => rng_en,
                  seed_in => seed, rnd => open, rnd_next => rng_next_slv);

    clause_ram : entity work.bram_sdp
        generic map (ADDR_W => CLAUSE_W, DATA_W => CLAUSE_WORD_W)
        port map (clk => clk, we => clause_we, waddr => clause_waddr, wdata => load_data,
                  raddr => clause_raddr, rdata => clause_rdata);

    copies : for j in 0 to 2 generate
        range_ram : entity work.bram_sdp
            generic map (ADDR_W => LIT_W, DATA_W => RANGE_WORD_W)
            port map (clk => clk, we => range_we, waddr => load_addr(LIT_W - 1 downto 0),
                      wdata => load_data(RANGE_WORD_W - 1 downto 0),
                      raddr => range_raddr(j), rdata => range_rdata(j));
        occ_ram : entity work.bram_sdp
            generic map (ADDR_W => OCC_W, DATA_W => CLAUSE_W)
            port map (clk => clk, we => occ_we, waddr => load_addr,
                      wdata => load_data(CLAUSE_W - 1 downto 0),
                      raddr => occ_raddr(j), rdata => occ_rdata(j));
        nt_ram : entity work.bram_sdp
            generic map (ADDR_W => CLAUSE_W, DATA_W => NT_W)
            port map (clk => clk, we => nt_we, waddr => nt_waddr, wdata => nt_wdata,
                      raddr => nt_raddr(j), rdata => nt_rdata(j));
    end generate;

    unsat_ram : entity work.bram_sdp
        generic map (ADDR_W => CLAUSE_W, DATA_W => CLAUSE_W)
        port map (clk => clk, we => unsat_we, waddr => unsat_waddr, wdata => unsat_wdata,
                  raddr => unsat_raddr, rdata => unsat_rdata);
    pos_ram : entity work.bram_sdp
        generic map (ADDR_W => CLAUSE_W, DATA_W => CLAUSE_W)
        port map (clk => clk, we => pos_we, waddr => pos_waddr, wdata => pos_wdata,
                  raddr => pos_raddr, rdata => pos_rdata);

    comb : process (all)
        variable v        : regs_t;
        variable rnd      : unsigned(31 downto 0);
        variable lit      : lit_t;
        variable nt_count : unsigned(NT_W - 1 downto 0);
        variable nt_new   : unsigned(NT_W - 1 downto 0);
        variable n_next   : unsigned(CLAUSE_W - 1 downto 0);
        variable start_j  : occ_t;
        variable len_j    : occ_t;
        variable best     : occ_t;
        variable mask     : std_logic_vector(2 downto 0);
        variable n_cand   : unsigned(1 downto 0);
        variable pick     : unsigned(1 downto 0);
        variable seen     : natural range 0 to 3;
        variable last_occ : boolean;
        variable fl_start : occ_t;
    begin
        v := r;
        rnd := unsigned(rng_next_slv);

        -- Defaults: no memory writes, reads at address 0, RNG idle, no pulses.
        rng_load <= '0';
        rng_en <= '0';
        clause_raddr <= (others => '0');
        range_raddr <= (others => (others => '0'));
        occ_raddr <= (others => (others => '0'));
        nt_raddr <= (others => (others => '0'));
        unsat_raddr <= (others => '0');
        pos_raddr <= (others => '0');
        nt_we <= '0';
        nt_waddr <= (others => '0');
        nt_wdata <= (others => '0');
        unsat_we <= '0';
        unsat_waddr <= (others => '0');
        unsat_wdata <= (others => '0');
        pos_we <= '0';
        pos_waddr <= (others => '0');
        pos_wdata <= (others => '0');
        flip_valid_c <= '0';
        init_end_c <= '0';
        step_end_c <= '0';

        -- Loading port: only meaningful in IDLE/DONE, written to every copy.
        -- (Plain if statements: Quartus Prime Lite does not accept the
        -- VHDL-2008 "x <= a when c else b" inside a process, GHDL does.)
        clause_we <= '0';
        range_we <= '0';
        occ_we <= '0';
        if load_sel = SEL_CLAUSE then
            clause_we <= load_we;
        end if;
        if load_sel = SEL_RANGE then
            range_we <= load_we;
        end if;
        if load_sel = SEL_OCC then
            occ_we <= load_we;
        end if;
        clause_waddr <= load_addr(CLAUSE_W - 1 downto 0);

        if r.state /= S_IDLE and r.state /= S_DONE then
            v.cycles := r.cycles + 1;
        end if;

        case r.state is
            when S_IDLE | S_DONE =>
                if start = '1' then
                    rng_load <= '1';
                    v.state := S_ASSIGN;
                    v.cnt := (others => '0');
                    v.n_vars := num_vars;
                    v.m_clauses := num_clauses;
                    v.p_thr := p_threshold;
                    v.max_fl := max_flips;
                    v.n_unsat := (others => '0');
                    v.flips := (others => '0');
                    v.cycles := (others => '0');
                    v.solved := '0';
                end if;

            -- n cycles: one draw per variable, top bit is its initial value.
            when S_ASSIGN =>
                rng_en <= '1';
                v.value(to_integer(r.cnt)) := rnd(31);
                if r.cnt = resize(r.n_vars, r.cnt'length) - 1 then
                    v.state := S_COUNT;
                    v.cnt := (others => '0');
                else
                    v.cnt := r.cnt + 1;
                end if;

            -- m + 1 cycles: read clause i in cycle i, count it in cycle i + 1.
            when S_COUNT =>
                n_next := r.n_unsat;
                if r.cnt < resize(r.m_clauses, r.cnt'length) then
                    clause_raddr <= resize(r.cnt, CLAUSE_W);
                end if;
                if r.cnt > 0 then
                    nt_count := (others => '0');
                    for j in 0 to 2 loop
                        if lit_true(r.value, lit_of(clause_rdata, j)) = '1' then
                            nt_count := nt_count + 1;
                        end if;
                    end loop;
                    nt_we <= '1';
                    nt_waddr <= resize(r.cnt - 1, CLAUSE_W);
                    nt_wdata <= std_logic_vector(nt_count);
                    if nt_count = 0 then
                        unsat_we <= '1';
                        unsat_waddr <= r.n_unsat;
                        unsat_wdata <= std_logic_vector(resize(r.cnt - 1, CLAUSE_W));
                        pos_we <= '1';
                        pos_waddr <= resize(r.cnt - 1, CLAUSE_W);
                        pos_wdata <= std_logic_vector(r.n_unsat);
                        n_next := r.n_unsat + 1;
                    end if;
                end if;
                v.n_unsat := n_next;
                if r.cnt = resize(r.m_clauses, r.cnt'length) then
                    init_end_c <= '1';
                    if n_next = 0 or r.max_fl = 0 then
                        if n_next = 0 then
                            v.solved := '1';
                        end if;
                        v.state := S_DONE;
                    else
                        v.state := S_PICK;
                    end if;
                else
                    v.cnt := r.cnt + 1;
                end if;

            -- 1 cycle: r_clause, read unsat_list[(r * n_unsat) >> 32].
            when S_PICK =>
                rng_en <= '1';
                unsat_raddr <= resize(scale(rnd, r.n_unsat), CLAUSE_W);
                v.state := S_CLAUSE;

            -- 1 cycle: r_noise, read clause_mem[c].
            when S_CLAUSE =>
                rng_en <= '1';
                v.r_noise := rnd;
                v.c := unsigned(unsat_rdata);
                clause_raddr <= unsigned(unsat_rdata);
                v.state := S_RANGES;

            -- 1 cycle: r_choice, each unit reads the range of its true literal.
            when S_RANGES =>
                rng_en <= '1';
                v.r_choice := rnd;
                for j in 0 to 2 loop
                    lit := lit_of(clause_rdata, j);
                    v.lits(j) := lit;
                    range_raddr(j) <= lit xor to_unsigned(1, LIT_W);
                end loop;
                v.state := S_BREAK;
                v.cnt := (others => '0');

            -- max(L) + 2 cycles: three pipelined walks over the true-literal lists.
            when S_BREAK =>
                if r.cnt = 0 then
                    best := (others => '0');
                    for j in 0 to 2 loop
                        start_j := unsigned(range_rdata(j)(OCC_W - 1 downto 0));
                        len_j := unsigned(range_rdata(j)(RANGE_WORD_W - 1 downto OCC_W)) - start_j;
                        v.br_start(j) := start_j;
                        v.br_len(j) := len_j;
                        v.breaks(j) := (others => '0');
                        if len_j > best then
                            best := len_j;
                        end if;
                    end loop;
                    v.max_len := best;
                    -- r_noise and r_choice are registered since CLAUSE/RANGES.
                    if resize(r.r_noise, 33) < r.p_thr then
                        v.walk := '1';
                    else
                        v.walk := '0';
                    end if;
                    v.pick2 := resize(scale(r.r_choice, to_unsigned(2, 2)), 2);
                    v.pick3 := resize(scale(r.r_choice, to_unsigned(3, 2)), 2);
                end if;
                for j in 0 to 2 loop
                    if r.cnt = 0 then
                        start_j := unsigned(range_rdata(j)(OCC_W - 1 downto 0));
                        len_j := unsigned(range_rdata(j)(RANGE_WORD_W - 1 downto OCC_W)) - start_j;
                    else
                        start_j := r.br_start(j);
                        len_j := r.br_len(j);
                    end if;
                    -- stage 0: issue occ_list read for entry cnt
                    occ_raddr(j) <= start_j + resize(r.cnt, OCC_W);
                    if resize(r.cnt, OCC_W + 1) < resize(len_j, OCC_W + 1) then
                        v.s1(j) := '1';
                    else
                        v.s1(j) := '0';
                    end if;
                    -- stage 1: occ data back, read its num_true
                    nt_raddr(j) <= unsigned(occ_rdata(j));
                    v.s2(j) := r.s1(j);
                    -- stage 2: count clauses with exactly one true literal
                    if r.s2(j) = '1' and unsigned(nt_rdata(j)) = 1 then
                        v.breaks(j) := r.breaks(j) + 1;
                    end if;
                end loop;
                if r.cnt /= 0 and r.cnt = resize(r.max_len, r.cnt'length) + 1 then
                    v.state := S_CHOOSE;
                else
                    v.cnt := r.cnt + 1;
                end if;

            -- 1 cycle: SKC rule.
            when S_CHOOSE =>
                best := r.breaks(0);
                for j in 1 to 2 loop
                    if r.breaks(j) < best then
                        best := r.breaks(j);
                    end if;
                end loop;
                if best /= 0 and r.walk = '1' then
                    v.pos := to_integer(r.pick3);
                else
                    mask := (others => '0');
                    n_cand := (others => '0');
                    for j in 0 to 2 loop
                        if r.breaks(j) = best then
                            mask(j) := '1';
                            n_cand := n_cand + 1;
                        end if;
                    end loop;
                    -- (r_choice * n_cand) >> 32, with n_cand in 1..3: 0, pick2 or pick3.
                    case to_integer(n_cand) is
                        when 2 => pick := r.pick2;
                        when 3 => pick := r.pick3;
                        when others => pick := (others => '0');
                    end case;
                    seen := 0;
                    for j in 0 to 2 loop
                        if mask(j) = '1' then
                            if seen = to_integer(pick) then
                                v.pos := j;
                            end if;
                            seen := seen + 1;
                        end if;
                    end loop;
                end if;
                v.state := S_FLIP_RANGE;

            -- 1 cycle: flip the value, read the range of the new true literal.
            when S_FLIP_RANGE =>
                lit := r.lits(r.pos);
                v.new_true := lit;
                v.value(to_integer(lit(LIT_W - 1 downto 1))) := not r.value(to_integer(lit(LIT_W - 1 downto 1)));
                v.flips := r.flips + 1;
                flip_valid_c <= '1';
                range_raddr(0) <= lit;
                v.state := S_FLIP;
                v.fl_list := '0';
                v.fl_first := '1';
                v.fl_k := (others => '0');
                v.micro := U_A;

            -- 3 cycles per occurrence (+1 per removal): new-true list, then new-false list.
            when S_FLIP =>
                v.fl_first := '0';
                n_next := r.n_unsat;
                last_occ := false;
                if r.fl_first = '1' then
                    fl_start := unsigned(range_rdata(0)(OCC_W - 1 downto 0));
                    v.fl_start := fl_start;
                    v.fl_len := unsigned(range_rdata(0)(RANGE_WORD_W - 1 downto OCC_W)) - fl_start;
                else
                    fl_start := r.fl_start;
                end if;

                case r.micro is
                    when U_A =>
                        occ_raddr(0) <= fl_start + r.fl_k;
                        v.micro := U_B;
                    when U_B =>
                        v.c := unsigned(occ_rdata(0));
                        nt_raddr(0) <= unsigned(occ_rdata(0));
                        v.micro := U_C;
                    when U_C =>
                        if r.fl_list = '0' then
                            nt_new := unsigned(nt_rdata(0)) + 1;
                        else
                            nt_new := unsigned(nt_rdata(0)) - 1;
                        end if;
                        nt_we <= '1';
                        nt_waddr <= r.c;
                        nt_wdata <= std_logic_vector(nt_new);
                        if r.fl_list = '0' and nt_new = 1 then
                            -- removal: fetch pos[c] and the last entry, swap next cycle
                            unsat_raddr <= r.n_unsat - 1;
                            pos_raddr <= r.c;
                            v.micro := U_D;
                        else
                            if r.fl_list = '1' and nt_new = 0 then
                                unsat_we <= '1';
                                unsat_waddr <= r.n_unsat;
                                unsat_wdata <= std_logic_vector(r.c);
                                pos_we <= '1';
                                pos_waddr <= r.c;
                                pos_wdata <= std_logic_vector(r.n_unsat);
                                n_next := r.n_unsat + 1;
                            end if;
                            last_occ := true;
                        end if;
                    when U_D =>
                        unsat_we <= '1';
                        unsat_waddr <= unsigned(pos_rdata);
                        unsat_wdata <= unsat_rdata;
                        pos_we <= '1';
                        pos_waddr <= unsigned(unsat_rdata);
                        pos_wdata <= pos_rdata;
                        n_next := r.n_unsat - 1;
                        last_occ := true;
                end case;
                v.n_unsat := n_next;

                -- After the last cycle of an occurrence: next occurrence, next list, or end of step.
                if last_occ then
                    v.micro := U_A;
                    if r.fl_k + 1 < r.fl_len then
                        v.fl_k := r.fl_k + 1;
                    elsif r.fl_list = '0' and r.br_len(r.pos) /= 0 then
                        v.fl_list := '1';
                        v.fl_k := (others => '0');
                        v.fl_start := r.br_start(r.pos);
                        v.fl_len := r.br_len(r.pos);
                    else
                        step_end_c <= '1';
                        if n_next = 0 or r.flips = r.max_fl then
                            if n_next = 0 then
                            v.solved := '1';
                        end if;
                            v.state := S_DONE;
                        else
                            v.state := S_PICK;
                        end if;
                    end if;
                end if;
        end case;

        -- abort: used by the portfolio to stop the walkers that lost, so the
        -- next instance can be loaded while nobody reads the memories. The
        -- registers (flips, cycles, assignment) are kept for the readout.
        if abort = '1' and r.state /= S_IDLE then
            v := r;
            v.state := S_IDLE;
        end if;

        rin <= v;
    end process;

    seq : process (clk)
    begin
        if rising_edge(clk) then
            if rst = '1' then
                r <= REGS_RESET;
            else
                r <= rin;
            end if;
        end if;
    end process;

    busy <= '1' when r.state /= S_IDLE and r.state /= S_DONE else '0';
    done <= '1' when r.state = S_DONE else '0';
    solved <= r.solved;
    flips <= r.flips;
    cycles <= r.cycles;
    flip_valid <= flip_valid_c;
    flip_var <= resize(r.lits(r.pos)(LIT_W - 1 downto 1), VAR_W + 1) + 1;
    init_end <= init_end_c;
    step_end <= step_end_c;
    assignment <= r.value;
end architecture rtl;
