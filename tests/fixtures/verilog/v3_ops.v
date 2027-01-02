module Ops(input wire signed [4:0] a, input wire signed [3:0] b, input wire [3:0] n,
           output wire signed [10:0] product, output wire [3:0] low,
           output wire [7:0] lsh, output wire [2:0] logical_r,
           output wire signed [2:0] arith_r, output wire [3:0] unsigned_r,
           output wire lt, ge, eq);
    assign product = a * b;
    assign low = a * n;
    assign lsh = a << n;
    assign logical_r = a >> n;
    assign arith_r = a >>> n;
    assign unsigned_r = n >>> 2;
    assign lt = a < b;
    assign ge = a >= n;
    assign eq = a == n;
endmodule
