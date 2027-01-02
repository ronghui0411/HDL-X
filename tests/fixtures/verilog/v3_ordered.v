module Ordered(input wire clk, input wire [7:0] a,b, output reg [7:0] first,
               output reg [7:0] last, output reg [7:0] previous);
    // private scratch
    reg [7:0] tmp;
    always @(posedge clk) begin
        tmp = a + b;
        first <= tmp;
        last <= a;
        tmp = tmp - b;
        last <= tmp + a;
        previous <= first;
    end
endmodule
