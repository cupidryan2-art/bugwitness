# 真实使用试验

2026-12-27，用 deepseek-flash 和 judged 处理几个**仍未关闭、修复还没有合并**的 issue，每个只跑 1 次。目的是看工具在真实场景里能不能用，不是评测，不并入主实验。没有在任何 issue 下发表内容。

## 结论

- 试了 4 个 issue：3 个跑完，1 个连环境都装不上。
- 跑完的 3 个都报告 `reproduced`。读完整 trace 后，3 个脚本都对应 issue 的**主要问题**。
- 其中 2 个只覆盖了主要问题，issue 里附带的说法没有测，**报告里也没有说明没测**。维护者如果只看报告，会以为整个 issue 都确认了。
- 裁判 3 次都是一次通过，没有拒绝过。所以这里同样没有证据表明裁判有用。
- trace 由 AI 阅读，还没有人复核。

## 跑完的 3 个

| issue | 版本 | 步数 | token | 费用（高峰价） | 脚本是否对应 issue |
|---|---|---|---|---|---|
| [mistune #586](https://github.com/lepture/mistune/issues/586) | `f7ec702` | 3 | 6,147 | $0.0016 | 对应，完整 |
| [parse #318](https://github.com/r1chardj0n3s/parse/issues/318) | `f2cddeb` | 5 | 23,783 | $0.0041 | 主要问题对应，附带问题没测 |
| [python-sortedcontainers #277](https://github.com/grantjenks/python-sortedcontainers/issues/277) | `3ac3586` | 4 | 13,524 | $0.0042 | 主要问题对应，另外两个说法没测 |

合计 $0.0098，上限是 $0.5。版本是运行当天默认分支的最新 commit。issue 原文存在 `real_use/`。

### mistune #586：空链接地址被改写后，标题变成了地址

脚本沿用 issue 的例子：把 `[text](<> "title")` 改写成 Markdown，再分别把改写前后的文本转成 HTML，比较两份 HTML 是否相同。

- 看到的：改写结果是 `[text]( "title")`，再解析得到 `<a href="%22title%22">`，与 issue 写的一字不差。
- 判断：对应。结论由“改写前后含义是否一致”算出来，这正是 issue 抱怨的事。

### parse #318：`{:e}` 不认识 `1e5`

脚本对 7 种写法（`1e5`、`1e-10`、`1E5`、`-2e+3`、`12e0`、`0e0`、`+1e5`）逐一解析，与正确的数值比较。

- 看到的：7 种全部返回 `None`。
- 判断：主要问题对应，而且覆盖了 issue 列出的全部写法。
- 不足：issue 还说 `{:,f}` 和 `{:,e}` 的千位分隔符也不能用，模型在思考里注意到了，决定不测（“Main reported bug enough.”），但报告没有写。`parse.search` 的例子也没有测。

### python-sortedcontainers #277：查找时比较了范围以外的元素

这个 bug 的返回值是对的，错在多做了比较，所以不能靠看结果来判断。模型自己写了一个会计数的 `__eq__`。

- 看到的：范围内只有 1 个元素，实际比较了 100,000 次，与 issue 写的数字一致。
- 判断：主要问题对应，写法也合适。
- 不足：issue 还说“超过上界时也会继续比较”和“范围外元素的比较异常会传出来”，两点都没有测，报告没有说明。

## 失败的 1 个

[dateutil #1710](https://github.com/dateutil/dateutil/issues/1710) 是最先选中的 3 个之一，在安装阶段就失败了，没有调用模型，没有花费。

原因：dateutil 的版本号由 git 历史生成（setuptools-scm），而沙箱有意去掉 git 历史，免得 agent 看到修复记录。这类库目前都用不了。发现之后换成了 mistune #586，沙箱没有改。

## 能说明什么，不能说明什么

- 3 个 issue 都是我挑的，正文自带可以直接运行的例子，属于容易的一类。含糊的、缺少信息的 issue 没有试。
- 这些 issue 没有合并的修复，所以没有“修复后版本”可以对照。脚本是否对应 issue，是读 trace 判断的，**没有在修好的版本上验证过它会改口**。
- mistune #586 和 python-sortedcontainers #277 当时各有一个未合并的修复 PR；parse #318 没有。
- 模型在 sortedcontainers 的思考里写了 “This is a bug recreation benchmark.”，它仍然以为自己在被测试。
