module Grid #(parameter ROWS=2)(input wire [4*ROWS-1:0] a,
                               output wire [4*ROWS-1:0] y);
    genvar i,j;
    generate
        for (i=0; i<ROWS; i=i+1) begin : rows_g
            for (j=1; j>=0; j=j-1) begin : lanes
                assign y[4*i+2*j+1:4*i+2*j] = ~a[4*i+2*j+1:4*i+2*j];
            end
        end
    endgenerate
endmodule
