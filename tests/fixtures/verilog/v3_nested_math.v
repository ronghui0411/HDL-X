module NestedMath(input wire signed [4:0] a,b, input wire [3:0] c,
                  output wire [8:0] wide, output wire [2:0] cut,
                  output wire signed [8:0] negative, output wire [8:0] staged);
    wire [2:0] mid;
    assign wide = a - (b + c);
    assign cut = (a - b) + (c - a);
    assign negative = (a + b) - (b - a);
    assign mid = a + (b - c);
    assign staged = mid + c;
endmodule
