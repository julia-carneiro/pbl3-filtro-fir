// Filtro FIR em Q15.16 sobre um bloco de amostras em RAM.
`timescale 1 ns / 1 ps

module fir_core #(
    parameter DATA_WIDTH  = 32,
    parameter FRAC_BITS   = 16,
    parameter ACC_WIDTH   = 64,
    parameter X_ADDR_BITS = 12,
    parameter H_ADDR_BITS = 9,
    parameter MEM_LATENCY = 1
)(
    input  wire                     clk,
    input  wire                     reset_n,
    input  wire                     start,
    output reg                      done,

    input  wire [H_ADDR_BITS:0]     n_taps,     // L, de 1 a 2^H_ADDR_BITS
    input  wire [X_ADDR_BITS:0]     n_out,      // n_out + L - 1 <= 2^X_ADDR_BITS

    output reg  [X_ADDR_BITS-1:0]   x_address,
    input  wire [DATA_WIDTH-1:0]    x_readdata,

    output reg  [H_ADDR_BITS-1:0]   h_address,
    input  wire [DATA_WIDTH-1:0]    h_readdata,

    output reg  [X_ADDR_BITS-1:0]   y_address,
    output reg  [DATA_WIDTH-1:0]    y_writedata,
    output reg                      y_write,

    output wire [2:0]               estado
);

    localparam [2:0] S_IDLE  = 3'd0;
    localparam [2:0] S_OUT   = 3'd1;    // zera o acumulador da saida n
    localparam [2:0] S_MAC   = 3'd2;    // pede h[k] e x[n-k], k = 0 .. L-1
    localparam [2:0] S_DRAIN = 3'd3;    // espera o ultimo produto entrar na soma
    localparam [2:0] S_NEXT  = 3'd4;
    localparam [2:0] S_DONE  = 3'd5;

    localparam integer YW = ACC_WIDTH - FRAC_BITS;
    localparam signed [YW-1:0] Y_MAX = {{(YW-DATA_WIDTH+1){1'b0}}, {(DATA_WIDTH-1){1'b1}}};
    localparam signed [YW-1:0] Y_MIN = {{(YW-DATA_WIDTH+1){1'b1}}, {(DATA_WIDTH-1){1'b0}}};
    localparam signed [ACC_WIDTH-1:0] ARRED =
        {{(ACC_WIDTH-FRAC_BITS){1'b0}}, 1'b1, {(FRAC_BITS-1){1'b0}}};

    reg [2:0]               state;
    reg [X_ADDR_BITS:0]     n;
    reg [X_ADDR_BITS:0]     n_ult;      // n_out - 1
    reg [H_ADDR_BITS:0]     k;
    reg [H_ADDR_BITS:0]     k_ult;      // L - 1
    reg [X_ADDR_BITS:0]     xa;         // n + (L-1) - k

    reg  start_d;
    wire start_pulse = start & ~start_d;

    // pipeline: endereco -> RAM (MEM_LATENCY) -> operandos -> produto -> soma
    reg  [MEM_LATENCY:0]           pede_v, pede_u;   // valido / ultimo termo
    reg                            op_v, op_u, pr_v, pr_u, fim;
    reg  signed [DATA_WIDTH-1:0]   x_op, h_op;
    reg  signed [2*DATA_WIDTH-1:0] prod;
    reg  signed [ACC_WIDTH-1:0]    acc;

    wire signed [ACC_WIDTH-1:0] acc_arred = acc + ARRED;
    wire signed [YW-1:0]        y_largo   = acc_arred >>> FRAC_BITS;
    wire [DATA_WIDTH-1:0]       y_sat     = (y_largo > Y_MAX) ? Y_MAX[DATA_WIDTH-1:0] :
                                            (y_largo < Y_MIN) ? Y_MIN[DATA_WIDTH-1:0] :
                                                                y_largo[DATA_WIDTH-1:0];

    wire pede     = (state == S_MAC);
    wire pede_fim = pede && (k == k_ult);

    assign estado = state;

    always @(posedge clk or negedge reset_n) begin
        if (!reset_n) begin
            start_d     <= 1'b0;
            state       <= S_IDLE;
            done        <= 1'b0;
            n           <= 0;
            n_ult       <= 0;
            k           <= 0;
            k_ult       <= 0;
            xa          <= 0;
            x_address   <= 0;
            h_address   <= 0;
            y_address   <= 0;
            y_writedata <= 0;
            y_write     <= 1'b0;
            pede_v      <= 0;
            pede_u      <= 0;
            op_v        <= 1'b0;
            op_u        <= 1'b0;
            pr_v        <= 1'b0;
            pr_u        <= 1'b0;
            fim         <= 1'b0;
            x_op        <= 0;
            h_op        <= 0;
            prod        <= 0;
            acc         <= 0;
        end else begin
            start_d <= start;
            y_write <= 1'b0;

            pede_v <= {pede_v[MEM_LATENCY-1:0], pede};
            pede_u <= {pede_u[MEM_LATENCY-1:0], pede_fim};

            op_v <= pede_v[MEM_LATENCY];
            op_u <= pede_u[MEM_LATENCY];
            if (pede_v[MEM_LATENCY]) begin
                x_op <= x_readdata;
                h_op <= h_readdata;
            end

            pr_v <= op_v;
            pr_u <= op_u;
            if (op_v)
                prod <= x_op * h_op;

            fim <= pr_v & pr_u;
            if (pr_v)
                acc <= acc + prod;

            case (state)
                S_IDLE: begin
                    done <= 1'b0;
                    if (start_pulse) begin
                        n     <= 0;
                        n_ult <= n_out - 1'b1;
                        k_ult <= n_taps - 1'b1;
                        state <= (n_taps == 0 || n_out == 0) ? S_DONE : S_OUT;
                    end
                end

                // o pipeline esta vazio aqui: nada mais escreve em acc
                S_OUT: begin
                    acc   <= 0;
                    k     <= 0;
                    xa    <= n + k_ult;
                    state <= S_MAC;
                end

                S_MAC: begin
                    x_address <= xa[X_ADDR_BITS-1:0];
                    h_address <= k[H_ADDR_BITS-1:0];
                    k         <= k + 1'b1;
                    xa        <= xa - 1'b1;
                    if (k == k_ult)
                        state <= S_DRAIN;
                end

                S_DRAIN: begin
                    if (fim) begin
                        y_address   <= n[X_ADDR_BITS-1:0];
                        y_writedata <= y_sat;
                        y_write     <= 1'b1;
                        state       <= S_NEXT;
                    end
                end

                S_NEXT: begin
                    if (n == n_ult) begin
                        state <= S_DONE;
                    end else begin
                        n     <= n + 1'b1;
                        state <= S_OUT;
                    end
                end

                S_DONE: begin
                    done <= 1'b1;
                    if (!start)
                        state <= S_IDLE;
                end

                default: state <= S_IDLE;
            endcase
        end
    end

endmodule
