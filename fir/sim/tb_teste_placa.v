`timescale 1 ns / 1 ps
// Mesma sequencia do fir/docs/teste_placa/teste_fir.sh, no fir_core.v com RAMs
// de 1 ciclo: as leituras saem no formato do devmem, para comparar com a placa.
//   vlog ../../Quartus/fir_core.v tb_teste_placa.v; vsim -c -do "run -all" tb_teste_placa
module tb_teste_placa;
    reg clk = 0, reset_n = 0, start = 0;
    always #10 clk = ~clk;
    reg [31:0] xmem [0:4095], hmem [0:511], ymem [0:4095];
    reg [15:0] n_taps = 0, n_out = 0;
    wire [11:0] xa, ya; wire [8:0] ha; wire [31:0] yd; wire yw, done; wire [2:0] est;
    reg [31:0] xq, hq;
    always @(posedge clk) begin xq <= xmem[xa]; hq <= hmem[ha]; if (yw) ymem[ya] <= yd; end
    fir_core dut (.clk(clk), .reset_n(reset_n), .start(start), .done(done),
        .n_taps(n_taps[9:0]), .n_out(n_out[12:0]), .x_address(xa), .x_readdata(xq),
        .h_address(ha), .h_readdata(hq), .y_address(ya), .y_writedata(yd), .y_write(yw), .estado(est));
    integer i;
    task dispara; begin
        @(posedge clk) start = 0; repeat (3) @(posedge clk); start = 1;
        repeat (2000) @(posedge clk);
        $display("  done = %0d", done);
    end endtask
    task mostra; begin
        for (i = 0; i < 5; i = i + 1) $display("  0x%08h = 0x%08h", 32'hC0054000 + 4*i, ymem[i]);
        @(posedge clk) start = 0; repeat (3) @(posedge clk);
        $display("  done depois de start=0: %0d", done);
    end endtask
    initial begin
        for (i = 0; i < 4096; i = i + 1) begin xmem[i] = 0; ymem[i] = 0; end
        for (i = 0; i < 512; i = i + 1) hmem[i] = 0;
        repeat (5) @(posedge clk); reset_n = 1;
        hmem[0] = 32'h00010000; hmem[1] = 32'h00020000; hmem[2] = 32'h00010000;
        xmem[0] = 0; xmem[1] = 0; xmem[2] = 32'h00030000; xmem[3] = 0;
        xmem[4] = 32'h00020000; xmem[5] = 32'h00050000; xmem[6] = 32'h00010000;
        n_taps = 3; n_out = 5;
        $display("== 3. h = 1, 2, 1"); dispara; mostra;
        hmem[0] = 32'h00008000; hmem[1] = 32'h00008000; hmem[2] = 32'h00008000;
        $display("== 4. h = 0.5, 0.5, 0.5"); dispara; mostra;
        $finish;
    end
endmodule
