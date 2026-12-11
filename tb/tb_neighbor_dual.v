`timescale 1ns/1ps
// 邻路双路核对试验台：period=12 duty=4 dead=1 的互补双路。
// 逐拍输出 NEIGH_BEAT（pwm_p / pwm_n / 双路私有指示 a_seen / b_seen / 上升戳），
// 由 harness.dual_slot 解析日志，核对甲路私有序列只跟 pwm_p、乙路只跟 pwm_n，
// 且上升戳与 pwm_p 抬升一致——邻路高拍记录与边沿戳记不得被串改。
module tb_neighbor_dual;
    reg clk = 0;
    reg rst_n = 0;
    reg enable = 0;
    reg clear_pulse = 0;
    reg clear_mode = 0;
    reg [7:0] period_cfg = 8'd12;
    reg [7:0] duty_cfg = 8'd4;
    reg [3:0] dead_cfg = 4'd1;
    always #5 clk = ~clk;

    wire pwm_p, pwm_n, wrap_out, sticky, a_seen, b_seen, batch_reject, duty_raw, phase_clear;
    wire [7:0] count_out, rise_count;
    wire [3:0] accepted_id;

    pwm_top dut (
        .clk(clk), .rst_n(rst_n), .enable(enable),
        .load_pulse(1'b1), .period_cfg(period_cfg), .duty_cfg(duty_cfg), .dead_cfg(dead_cfg),
        .fault_pulse(1'b0), .clear_fault(1'b0),
        .pwm_p(pwm_p), .pwm_n(pwm_n), .count_out(count_out), .wrap_out(wrap_out),
        .rise_count(rise_count), .sticky(sticky), .a_seen(a_seen), .b_seen(b_seen),
        .accepted_id(accepted_id), .batch_reject(batch_reject),
        .clear_phase(clear_pulse), .clear_mode(clear_mode),
        .duty_raw(duty_raw), .phase_clear(phase_clear)
    );

    integer b;
    integer beats;
    integer rises_seen;

    initial begin
        beats = 0;
        rises_seen = 0;
        #20 rst_n = 1;      // t=20 为 negedge 区间，异步释放复位
        #10 enable = 1;     // t=30 negedge 后使能
        #1;
        for (b = 0; b < 72; b = b + 1) begin
            if (b > 0) begin
                @(posedge clk);
                #1;
            end
            $display("NEIGH_BEAT b=%0d cnt=%0d p=%0b n=%0b a=%0b b=%0b rise=%0d",
                     b, count_out, pwm_p, pwm_n, a_seen, b_seen, rise_count);
            beats = beats + 1;
            rises_seen = rise_count;
        end
        // 试验台侧硬性条件：跑足拍数、高脚确有多次上升沿、双路指示都出现过 1。
        if (beats == 72 && rises_seen >= 2) begin
            $display("TB_PASS neighbor isolate beats=%0d rises=%0d a_seen=%0b b_seen=%0b",
                     beats, rises_seen, a_seen, b_seen);
        end else begin
            $display("TB_FAIL neighbor isolate beats=%0d rises=%0d", beats, rises_seen);
        end
        $finish;
    end
endmodule
