// 清相钩：把一记清相信号按当前清相口径接到周期计数。
// clear_mode=0 (wrap_clear 归零重数)：清相有效拍把相位计数同步拨回 0，
//   清相之后从第零相重新抬升，旧相位串不再延续。
// clear_mode=1 (wrap_hold 续跑留相)：清相只留戳记，不拨相位，
//   高拍记录与高低轮换顺着清相前的当前相位继续走。
// 冷启动（rst_n 拉低）永远从 count=0 起步，这条规矩不受口径切换影响。
module clear_phase (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       clear_pulse, // 外部打进的清相信号（一拍）
    input  wire       clear_mode,  // 0=归零重数 wrap_clear；1=续跑留相 wrap_hold
    output wire       phase_clr,   // 送往 period_counter 的同步归零请求
    output reg        clear_hit    // 清相钩受理戳记（两种口径都记，供观测/日志）
);
    // 归零口径下接通清相->归零；留相口径下这道门断开，相位自由续跑。
    assign phase_clr = clear_pulse & ~clear_mode;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n)
            clear_hit <= 1'b0;
        else
            clear_hit <= clear_pulse;
    end
endmodule
