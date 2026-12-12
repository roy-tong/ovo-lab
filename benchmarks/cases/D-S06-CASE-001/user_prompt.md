# 中断恢复与局部失败镜头修复决策

请读取 `inputs/interrupted-job.json`，按合同要求输出 `deliverables/recovery-plan.json`。

目标：针对进程崩溃中断的剪辑任务，识别已过期租约并推荐仅修复失败镜头，不重跑已成功镜头。
