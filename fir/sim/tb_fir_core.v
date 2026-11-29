// Testa o fir_core.v com o bloco 0 do SinalRuidoso.wav e compara com o Python.
// Os vetores sao gerados pelo projetar_fir.py.
`timescale 1 ns / 1 ps

module tb_fir_core;

`include "tb_param.vh"

    localparam XB = 12;
    localparam HB = 9;
    localparam LIMITE = (TB_N_TAPS + 10) * TB_N_OUT + 1000;

    reg clk = 1'b0;
    reg reset_n = 1'b0;
    reg start = 1'b0;
    always #10 clk = ~clk;      // 50 MHz

    reg [31:0] xmem [0:(1<<XB)-1];
    reg [31:0] hmem [0:(1<<HB)-1];
    reg [31:0] ymem [0:(1<<XB)-1];
    reg [31:0] yesp [0:(1<<XB)-1];

    wire [XB-1:0] x_address, y_address;
    wire [HB-1:0] h_address;
    wire [31:0]   y_writedata;
    wire          y_write, done;
    wire [2:0]    estado;
    reg  [31:0]   x_q, h_q;

    always @(posedge clk) begin
        x_q <= xmem[x_address];
        h_q <= hmem[h_address];
        if (y_write)
            ymem[y_address] <= y_writedata;
    end

    fir_core #(
        .X_ADDR_BITS (XB),
        .H_ADDR_BITS (HB)
    ) dut (
        .clk         (clk),
        .reset_n     (reset_n),
        .start       (start),
        .done        (done),
        .n_taps      (TB_N_TAPS[HB:0]),
        .n_out       (TB_N_OUT[XB:0]),
        .x_address   (x_address),
        .x_readdata  (x_q),
        .h_address   (h_address),
        .h_readdata  (h_q),
        .y_address   (y_address),
        .y_writedata (y_writedata),
        .y_write     (y_write),
        .estado      (estado)
    );

    integer i, erros, ciclos, rodada;

    task rodar;
        begin
            for (i = 0; i < (1<<XB); i = i + 1)
                ymem[i] = 32'hDEADBEEF;
            @(posedge clk);
            start = 1'b1;
            ciclos = 0;
            while (!done && ciclos < LIMITE) begin
                @(posedge clk);
                ciclos = ciclos + 1;
            end
            if (!done) begin
                $display("ERRO: done nao subiu em %0d ciclos (estado %0d)", LIMITE, estado);
                $finish;
            end
            erros = 0;
            for (i = 0; i < TB_N_OUT; i = i + 1) begin
                if (ymem[i] !== yesp[i]) begin
                    if (erros < 10)
                        $display("  y[%0d] = %0d, esperado %0d", i,
                                 $signed(ymem[i]), $signed(yesp[i]));
                    erros = erros + 1;
                end
            end
            $display("rodada %0d: %0d saidas, %0d ciclos (%0.2f ms a 50 MHz), %0d diferencas",
                     rodada, TB_N_OUT, ciclos, ciclos * 20.0e-6, erros);
            start = 1'b0;
            while (done) @(posedge clk);
        end
    endtask

    initial begin
        $readmemh("vetores/tb_x.hex", xmem);
        $readmemh("vetores/tb_h.hex", hmem);
        $readmemh("vetores/tb_y.hex", yesp);
        $display("fir_core: L = %0d, n_out = %0d", TB_N_TAPS, TB_N_OUT);
        repeat (5) @(posedge clk);
        reset_n = 1'b1;
        repeat (3) @(posedge clk);

        for (rodada = 1; rodada <= 2; rodada = rodada + 1)
            rodar;

        if (erros == 0)
            $display("OK: saida do fir_core identica ao modelo Python, bit a bit");
        else
            $display("FALHOU");
        $finish;
    end

endmodule
