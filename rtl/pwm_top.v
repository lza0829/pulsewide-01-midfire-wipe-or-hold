`include "pwm_params.vh"
// 合装顶层：周期 + 占空 + 死区 + 边沿 + 清相钩 + 双路钩 + 故障 + 合装
module pwm_top (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       enable,
    input  wire       load_pulse,
    input  wire [7:0] period_cfg,
    input  wire [7:0] duty_cfg,
    input  wire [3:0] dead_cfg,
    input  wire       fault_pulse,
    input  wire       clear_fault,
    output wire       pwm_p,
    output wire       pwm_n,
    output wire [7:0] count_out,
    output wire       wrap_out,
    output wire [7:0] rise_count,
    output wire       sticky,
    output wire       a_seen,
    output wire       b_seen,
    output wire [3:0] accepted_id,
    output wire       batch_reject,
    // 清相钩外接面（追加在末尾，旧试验台按名连接不受影响）
    input  wire       clear_phase, // 清相信号
    input  wire       clear_mode,  // 0=归零重数；1=续跑留相
    output wire       duty_raw,     // 占空对照轨 raw_high（死区前）
    output wire       phase_clear  // 清相钩实际送进计数器的归零请求
);
    wire [7:0] period_live;
    wire [7:0] duty_live;
    wire [7:0] count;
    wire       wrap;
    wire       raw_high;
    wire       out_high;
    wire       out_low;
    wire       phase_clr;
    wire       clear_hit;

    mid_reload u_mid (
        .clk(clk), .rst_n(rst_n), .load_pulse(load_pulse),
        .period_in(period_cfg), .duty_in(duty_cfg),
        .period_live(period_live), .duty_live(duty_live)
    );

    clear_phase u_clear (
        .clk(clk), .rst_n(rst_n),
        .clear_pulse(clear_phase), .clear_mode(clear_mode),
        .phase_clr(phase_clr), .clear_hit(clear_hit)
    );

    period_counter u_cnt (
        .clk(clk), .rst_n(rst_n), .enable(enable),
        .period(period_live), .count(count), .wrap(wrap),
        .phase_clr(phase_clr)
    );

    duty_compare u_duty (
        .count(count), .duty(duty_live), .high(raw_high)
    );
    assign duty_raw = raw_high;
    assign phase_clear = phase_clr;

    deadtime_insert u_dead (
        .clk(clk), .rst_n(rst_n), .raw_high(raw_high),
        .dead(dead_cfg), .out_high(out_high), .out_low(out_low)
    );

    pwm_shaper u_shape (
        .hi(out_high), .lo(out_low), .pwm_p(pwm_p), .pwm_n(pwm_n)
    );

    edge_stamp u_edge (
        .clk(clk), .rst_n(rst_n), .sample(pwm_p), .rise_count(rise_count)
    );

    fault_sticky u_fault (
        .clk(clk), .rst_n(rst_n), .fault_pulse(fault_pulse),
        .clear(clear_fault), .sticky(sticky)
    );

    dual_channel u_dual (
        .clk(clk), .rst_n(rst_n), .a_high(pwm_p), .b_high(pwm_n),
        .a_seen(a_seen), .b_seen(b_seen)
    );

    batch_pack u_batch (
        .clk(clk), .rst_n(rst_n), .pack_id(4'd1), .pack_bad(1'b0),
        .accepted_id(accepted_id), .reject(batch_reject)
    );

    assign count_out = count;
    assign wrap_out = wrap;
endmodule
