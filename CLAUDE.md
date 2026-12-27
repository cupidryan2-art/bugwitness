# BugWitness

输入一个 GitHub issue，agent 在沙箱里尝试复现，由普通程序（不是模型）裁判复现是否成立。同时是论文实验平台：agent 误报“复现成功”，主要由模型决定还是由 harness 决定？

## 硬规则

- 每个阶段单独 git commit。只有用户当次明确要求时才能 push、改变仓库可见性或在 GitHub 发内容。
- 只能改动本目录。同级的其他项目一律不许修改。
- 任何时候都不把 API key 显示在终端、日志、文档或回复里，不提交 `.env`。
- 来自 issue 的脚本只在 Docker 沙箱里运行，不用 `--backend local`。
- 不为了让测试通过而放宽裁判或删除测试。
- 第一版不加多 agent、向量库、网页界面、自动修 bug。
- 三种 harness（simple / exits / judged）除了各自的定义差异，提示词、工具、预算、截断必须完全一致。
- 没有真实运行过的结果，不许写进任何文档。
- 会花 API 费用的命令，只有用户明确同意后才能运行，并且必须带 `--max-usd`。
- 不启动正式实验（240 次和 120 次），除非用户明确要求。
- `docs/EXPERIMENT.md` 是第 2 版，在主实验之前定稿，只能往“变更记录”里追加。主实验已完成，结果见 `docs/RESULTS.md`，按标准停止，不要自行扩大。

## 常用命令

```bash
. .venv/bin/activate
BW_TEST_BACKEND=docker pytest -q -n 6        # 全部测试，约 20 秒
scripts/validate_all.sh                      # 验证 20 个 case（有缓存时约 10 秒）
bugwitness --backend docker validate cases/more-itertools-1407
bugwitness report runs/<目录>                # 汇总结果，不花钱
bugwitness trace runs/<目录>/<运行编号>      # 读一次运行的完整过程，不花钱
bugwitness experiment --models deepseek-flash --dry-run   # 只看会跑多少次
```

改完代码后，两条检查命令都通过才能提交。

## 代码地图

- `case.py` issue → case.json；`sandbox.py` 安装和隔离运行；`harness.py` agent 循环和三种 harness
- `judge.py` 在线裁判，不知道答案；`grade.py` 离线评分，知道答案。两者不能混用
- `experiment.py` 跑网格、断点续跑、统计；`llm.py` 模型接口；`models.json` 模型和价格
- `cases/` 实验用的 20 个 case；`real_use/` 真实使用试验的 3 个未修复 issue，不进实验
- `prepare()` 的产物有变化时，要改 `sandbox.py` 里的 `LAYOUT`，否则会用旧缓存

## 坑

- Mac 合盖睡眠后 Docker（OrbStack）可能卡死，表现为 `docker ps` 不返回。开盖等一会儿通常会恢复。重启前先确认里面有没有别的项目的容器。
