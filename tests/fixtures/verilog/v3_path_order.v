module PathOrder(input wire clk, rst, en, input wire [1:0] op,
                 input wire [7:0] d, output reg [7:0] q, previous);
    reg [7:0] tmp;
    always @(posedge clk or posedge rst) begin
        if (rst) begin
            tmp = 8'b00000000;
            q <= tmp;
            previous <= tmp;
        end else begin
            if (en) begin
                case (op)
                    2'b00: tmp = d;
                    2'b01: tmp = ~d;
                    default: tmp = d + q;
                endcase
            end else tmp = q;
            previous <= q;
            q <= tmp;
            if (en) begin
                tmp = tmp + d;
                q <= tmp;
            end
        end
    end
endmodule
