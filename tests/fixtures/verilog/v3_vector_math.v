module VectorMath(input wire signed [3:0] a, input wire [2:0] b,
                  output wire [5:0] sum, output wire signed [1:0] diff,
                  output wire [5:0] ext, output wire signed [1:0] cut,
                  output wire signed [5:0] twice);
    assign sum = a + b;
    assign diff = b - a;
    assign ext = a;
    assign cut = a;
    assign twice = a + a;
endmodule
