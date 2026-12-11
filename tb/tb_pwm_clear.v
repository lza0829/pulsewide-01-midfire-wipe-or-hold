`timescale 1ns/1ps
// 清相口径矩阵试验台：
//   样本 0 half    半圈附近清相      c=8  (period=16 duty=6 dead=0)
//   样本 1 early    更早拍位清相      c=4  (同基线)
//   样本 2 end      紧贴周期末尾清相  c=15 (同基线)
//   样本 3 deadgap 死区同低空隙窗内  c=10 (period=16 duty=8 dead=3)
//   样本 4 full     全程未清相满圈对照 c=-1 (基线)
// 每个样本分别在 clear_mode=0(归零重数 wrap_clear) 与 1(续跑留相 wrap_hold) 下跑 32 拍，
// 逐拍输出 CLEAR_BEAT 记录，供 harness.clear_phase 解析并与口径契约对拍。
module tb_pwm_clear;
    reg clk = 0;
    reg rst_n = 0;
    reg enable = 0;
    reg clear_pulse = 0;
    reg clear_mode = 0;
    reg [7:0] period_cfg = 8'd16;
    reg [7:0] duty_cfg = 8'd6;
    reg [3:0] dead_cfg = 4'd0;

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

    integer errors;
    integer beat_count;

    task automatic record_beat;
        input integer cid;
        input integer mode;
        input integer b;
        input integer cpos;
        begin
            $display("CLEAR_BEAT cid=%0d mode=%0d b=%0d cnt=%0d raw=%0b p=%0b n=%0b rise=%0d clr=%0b",
                     cid, mode, b, count_out, duty_raw, pwm_p, pwm_n, rise_count, phase_clear);
            // RTL 级口径对齐检查（采样点为沿后 #1，已稳定）
            if (cpos >= 0 && b == cpos) begin
                if (mode == 0) begin
                    if (count_out !== 8'd0) begin
                        $display("CLEAR_FAIL align cid=%0d mode=clear c=%0d cnt=%0d want=0",
                                 cid, cpos, count_out);
                        errors = errors + 1;
                    end
                end else begin
                    if (count_out !== cpos[7:0]) begin
                        $display("CLEAR_FAIL align cid=%0d mode=hold c=%0d cnt=%0d want=%0d",
                                 cid, cpos, count_out, cpos);
                        errors = errors + 1;
                    end
                end
            end
            beat_count = beat_count + 1;
        end
    endtask

    task automatic run_case;
        input integer cid;
        input integer mode;
        input integer cpos;
        input integer per;
        input integer dut;
        input integer dead;
        input integer wlen;
        integer b;
        begin
            clear_mode = mode[0];
            period_cfg = per[7:0];
            duty_cfg   = dut[7:0];
            dead_cfg   = dead[3:0];
            clear_pulse = 1'b0;
            rst_n = 1'b0;
            enable = 1'b0;
            repeat (3) @(negedge clk);
            @(negedge clk);
            rst_n = 1'b1;
            enable = 1'b1;
            #1;
            // 第 0 拍：冷启动复位值 count=0，从零相位起步（既有规矩）
            record_beat(cid, mode, 0, cpos);
            for (b = 1; b < wlen; b = b + 1) begin
                if (cpos >= 0 && b == cpos)
                    clear_pulse = 1'b1;
                else
                    clear_pulse = 1'b0;
                @(posedge clk);
                #1;
                record_beat(cid, mode, b, cpos);
                clear_pulse = 1'b0;
            end
            $display("CLEAR_CASE_DONE cid=%0d mode=%0d c=%0d per=%0d duty=%0d dead=%0d",
                     cid, mode, cpos, per, dut, dead);
        end
    endtask

    initial begin
        errors = 0;
        beat_count = 0;
        $display("CLEAR_MATRIX_START ids=0:half,1:early,2:end,3:deadgap,4:full beats=32");
        // 半圈附近清相：c=8
        run_case(0, 0, 8,  16, 6, 0, 32);
        run_case(0, 1, 8,  16, 6, 0, 32);
        // 更早拍位清相：c=4
        run_case(1, 0, 4,  16, 6, 0, 32);
        run_case(1, 1, 4,  16, 6, 0, 32);
        // 紧贴周期末尾：c=15
        run_case(2, 0, 15, 16, 6, 0, 32);
        run_case(2, 1, 15, 16, 6, 0, 32);
        // 落在死区同低空隙窗内：c=10（period16 duty8 dead3，下降沿后的同低窗）
        run_case(3, 0, 10, 16, 8, 3, 32);
        run_case(3, 1, 10, 16, 8, 3, 32);
        // 全程未清相满圈对照
        run_case(4, 0, -1, 16, 6, 0, 32);
        run_case(4, 1, -1, 16, 6, 0, 32);

        if (errors == 0 && beat_count == 320) begin
            $display("TB_PASS clear_matrix cases=5 modes=2 beats=32 records=%0d", beat_count);
        end else begin
            $display("TB_FAIL clear_matrix errors=%0d records=%0d", errors, beat_count);
        end
        $finish;
    end
endmodule
