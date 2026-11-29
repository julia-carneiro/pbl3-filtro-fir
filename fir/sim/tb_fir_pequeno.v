// Teste pequeno do fir_core.v: h = 1, 2, 1 e x = 3, 0, 2, 5, 1.
`timescale 1 ns / 1 ps

module tb_fir_pequeno;

    localparam XB = 12;
    localparam HB = 9;
    localparam L  = 3;
    localparam NO = 5;
    localparam UM = 65536;

    reg clk = 1'b0;
    reg reset_n = 1'b0;
    reg start = 1'b0;
    always #10 clk = ~clk;

    reg [31:0] xmem [0:(1<<XB)-1];
    reg [31:0] hmem [0:(1<<HB)-1];
    reg [31:0] ymem [0:(1<<XB)-1];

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
        .n_taps      (L[HB:0]),
        .n_out       (NO[XB:0]),
        .x_address   (x_address),
        .x_readdata  (x_q),
        .h_address   (h_address),
        .h_readdata  (h_q),
        .y_address   (y_address),
        .y_writedata (y_writedata),
        .y_write     (y_write),
        .estado      (estado)
    );

    integer h [0:L-1];
    integer x [0:NO-1];
    integer n, k, esperado, obtido, erros;

    function integer xv(input integer i);
        xv = (i < 0) ? 0 : x[i];
    endfunction

    initial begin
        h[0] = 1; h[1] = 2; h[2] = 1;
        x[0] = 3; x[1] = 0; x[2] = 2; x[3] = 5; x[4] = 1;

        for (k = 0; k < L; k = k + 1)
            hmem[k] = h[k] * UM;
        for (n = 0; n < L-1; n = n + 1)
            xmem[n] = 0;
        for (n = 0; n < NO; n = n + 1)
            xmem[L-1+n] = x[n] * UM;

        repeat (5) @(posedge clk);
        reset_n = 1'b1;
        repeat (3) @(posedge clk);

        start = 1'b1;
        wait (done);
        @(posedge clk);
        start = 1'b0;

        $display("");
        $display("h = 1, 2, 1    x = 3, 0, 2, 5, 1");
        $display("y[n] = 1*x[n] + 2*x[n-1] + 1*x[n-2]");
        $display("");
        erros = 0;
        for (n = 0; n < NO; n = n + 1) begin
            esperado = h[0]*xv(n) + h[1]*xv(n-1) + h[2]*xv(n-2);
            obtido   = $signed(ymem[n]) / UM;
            $display("y[%0d] = 1*%0d + 2*%0d + 1*%0d = %0d   |  fir_core deu %0d   %s",
                     n, xv(n), xv(n-1), xv(n-2), esperado, obtido,
                     (obtido == esperado && ymem[n] % UM == 0) ? "OK" : "ERRADO");
            if (obtido != esperado || ymem[n] % UM != 0)
                erros = erros + 1;
        end
        $display("");
        if (erros == 0)
            $display("OK: o fir_core fez a mesma conta do papel");
        else
            $display("FALHOU: %0d saidas diferentes", erros);
        $finish;
    end

endmodule
