-- Simple dual-port block RAM: one write port, one read port, one clock.
--
-- Read data is registered: an address presented in cycle t gives its data in
-- cycle t+1, which is how an M10K behaves and what the cycle model assumes.
-- Written this way, Quartus infers block RAM. A read and a write to the same
-- address in the same cycle return the old data; the walker never does that,
-- and the cycle model relies on it not happening.

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity bram_sdp is
    generic (
        ADDR_W : positive;
        DATA_W : positive
    );
    port (
        clk   : in  std_logic;
        we    : in  std_logic;
        waddr : in  unsigned(ADDR_W - 1 downto 0);
        wdata : in  std_logic_vector(DATA_W - 1 downto 0);
        raddr : in  unsigned(ADDR_W - 1 downto 0);
        rdata : out std_logic_vector(DATA_W - 1 downto 0)
    );
end entity bram_sdp;

architecture rtl of bram_sdp is
    type mem_t is array (0 to 2 ** ADDR_W - 1) of std_logic_vector(DATA_W - 1 downto 0);
    signal mem : mem_t := (others => (others => '0'));
begin
    process (clk)
    begin
        if rising_edge(clk) then
            if we = '1' then
                mem(to_integer(waddr)) <= wdata;
            end if;
            rdata <= mem(to_integer(raddr));
        end if;
    end process;
end architecture rtl;
