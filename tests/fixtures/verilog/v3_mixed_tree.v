module MixedTree(input wire signed [4:0] a, b, input wire [3:0] c,
                 output wire [8:0] wide, output wire [2:0] cut,
                 output wire signed [8:0] negative, output wire [8:0] staged);
    assign wide = ((a + b) * c) - (c << 2);
    assign cut = (a * b) >> 2;
    assign negative = ((a - b) * b) >>> c;
    assign staged = (a >>> 2) + (b * c);
endmodule
