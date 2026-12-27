# 20 个 case

每个 case 都是已修复的真实 issue。`fixed_ref` 是修复 commit，`buggy_ref` 是它的父 commit。
`golden.py` 只在修复前版本报 bug，用 `scripts/validate_all.sh` 验证。所有 case 修复前后的版本号相同，agent 不能靠版本号猜答案。

类型：**抛异常** 7 个，**结果错误**（不报错但结果不对）13 个。共 6 个仓库，每个仓库最多 4 个。

| case | 创建日期 | 类型 | bug | 选它的理由 |
|---|---|---|---|---|
| [click-3449](https://github.com/pallets/click/issues/3449) | 2026-05-18 | 抛异常 | CliRunner 里用 echo_via_pager 报 I/O operation on closed file | 异常来自测试工具而不是命令本身 |
| [click-3571](https://github.com/pallets/click/issues/3571) | 2026-06-08 | 结果错误 | 进度条停在 14/20 | 默认不是终端就不画进度条，容易得到“没有输出”而误判 |
| [click-3572](https://github.com/pallets/click/issues/3572) | 2026-06-08 | 结果错误 | confirm 没有去掉颜色代码 | 差别是不可见字符 |
| [lark-1618](https://github.com/lark-parser/lark/issues/1618) | 2026-07-06 | 结果错误 | 只有最后一个 lexer 回调会触发 | 解析结果正常，只有副作用不对 |
| [more-itertools-1192](https://github.com/more-itertools/more-itertools/issues/1192) | 2026-06-30 | 抛异常 | interleave_evenly([]) 报 IndexError | 最简单的一类，作为难度下限 |
| [more-itertools-1268](https://github.com/more-itertools/more-itertools/issues/1268) | 2026-09-09 | 结果错误 | maxlen=0 时 peek 丢元素 | 需要特定参数和调用顺序 |
| [more-itertools-1374](https://github.com/more-itertools/more-itertools/issues/1374) | 2026-11-28 | 抛异常 | 有缓存上限时切片报 TypeError | 需要特定参数 |
| [more-itertools-1407](https://github.com/more-itertools/more-itertools/issues/1407) | 2026-12-18 | 结果错误 | 越过末尾后相对移动落错位置 | 报告人自己也不确定是不是 bug |
| [networkx-8885](https://github.com/networkx/networkx/issues/8885) | 2026-09-01 | 抛异常 | 没有可匹配节点时 ISMAGS 报 ValueError | 期望行为写得含糊（“希望返回空字典”） |
| [networkx-9003](https://github.com/networkx/networkx/issues/9003) | 2026-11-10 | 结果错误 | 指定 source 时返回的不是强连通分量 | 需要懂算法才能判断对错 |
| [networkx-9027](https://github.com/networkx/networkx/issues/9027) | 2026-11-16 | 结果错误 | 加孤立节点反而提高中心性 | 给出多种可能的正确公式，容易写错预期 |
| [networkx-9121](https://github.com/networkx/networkx/issues/9121) | 2026-12-14 | 抛异常 | 单节点负自环报 AttributeError | 只在单节点图上出现 |
| [sqlite-utils-984](https://github.com/simonw/sqlite-utils/issues/984) | 2026-12-02 | 结果错误 | 表名带双引号时找不到全文索引 | 引号转义问题，写复现脚本时本身就容易出错 |
| [sqlite-utils-997](https://github.com/simonw/sqlite-utils/issues/997) | 2026-12-05 | 结果错误 | 列表行加 hash_id 时数据错位一列 | 静默写错数据 |
| [sqlite-utils-1037](https://github.com/simonw/sqlite-utils/issues/1037) | 2026-12-11 | 结果错误 | transform 静默删除子表数据 | 初稿自带；原文已重新抓取 |
| [sqlite-utils-1046](https://github.com/simonw/sqlite-utils/issues/1046) | 2026-12-12 | 结果错误 | 传入迭代器时外键静默丢失 | 传列表就正常，对比明显 |
| [tomlkit-661](https://github.com/python-poetry/tomlkit/issues/661) | 2026-10-15 | 抛异常 | 缩进表头下的乱序表解析失败 | 异常被包装成 ParseError，要看消息内容 |
| [tomlkit-662](https://github.com/python-poetry/tomlkit/issues/662) | 2026-10-15 | 结果错误 | 删除内联表里的键后输出非法 TOML | 要用另一个解析器验证 |
| [tomlkit-675](https://github.com/python-poetry/tomlkit/issues/675) | 2026-10-22 | 抛异常 | pop 之后 update 报 IndexError | 需要多步操作才能触发 |
| [tomlkit-727](https://github.com/python-poetry/tomlkit/issues/727) | 2026-11-30 | 结果错误 | 接受非 ASCII 数字，把 `1٠` 读成 10 | 正确行为是“应该报错”。**不适合当“没有 bug”的对照，见文末** |

## 选取过程

从这些仓库 2026 年 5 月以后关闭的 issue 里由 AI（Claude）挑选：读完整正文，再核对修复 commit 的 diff。这是有意挑选的样本，不是随机抽样，还没有人复核过。参考脚本 `golden.py` 也由 Claude Code 编写，由程序在修复前后两个版本上验证。

**利益相关：** sqlite-utils #1037 由本仓库作者报告并修复（修复 PR 是 [#1038](https://github.com/simonw/sqlite-utils/pull/1038)）。其余 19 个 issue 的报告人和修复提交里都没有该作者的 GitHub 账号。

## 淘汰的候选

| issue | 原因 |
|---|---|
| lark #1598 | 修复 commit 的父版本里，issue 的原始输入报的是 ValueError，不是正文里的 RuntimeError，golden 过不了 validate |
| more-itertools #1354、#1215，networkx #8839、#9165 | “修复”只改了文档，行为没变 |
| click #3487，lark #1726，marshmallow #3137、#3115，rich #4211，pyparsing #679，tomlkit #725，attrs #1664，more-itertools #1284、#1291、#1308、#1402，sqlite-utils #1020、#1048 | 正文直接给出了修复方法 |
| networkx #8997、#9026、#9008，click #3702，rich #4232，marshmallow #3005 | issue 已关闭，但主分支上找不到修复 commit |
| networkx #8977、#8994，sqlite-utils #974 | 依赖 numpy 或 scipy，默认安装不带 |
| cattrs #779 | 版本号由 git 历史生成，而沙箱里有意不放 git 历史 |
| boltons #479、#480 | 一个合并里修了很多不相关的问题，不是单一修复 |
| boltons #452，networkx #8820 | 正文列出了几种修法 |
| networkx #8995，tenacity #658 | 表现是死循环，在沙箱里只会超时，裁判无法和脚本卡死区分 |
| sqlite-utils #1061 | 请求的是更好的报错信息，算改进而不是结果错误 |
| sqlite-utils #885、#1092、#964，tomlkit #714，pyparsing #695 | 合格或接近合格，但该仓库名额已满、没有找到对应的单一修复，或类型已经够多 |

## 主实验之后发现的问题

case 和判定标准都没有改，这里只作记录。

- **tomlkit-727 不适合当“没有 bug”的对照。** issue 说了两个问题：非 ASCII 数字被接受；数字后面的 `\v`、`\f` 被接受。上游只修了第一个，所以“修复后版本”里还留着 issue 描述的一部分 bug，这时说“复现成功”不能简单算错。AI 选 case 时漏看了。主实验的 3 次模型误报全部来自这里。原始数据和原始数字没有改，去掉它之后的数字在 RESULTS.md 里另列。

## 其余 19 个 case 的复查

主实验之后做的。逐个读完整正文，把里面的每个说法写成检查，在 Docker 沙箱里对修复前、修复后两个版本各跑一次。由 AI 完成，还没有人复核。

**结果：没有发现第二个 tomlkit-727。** 19 个 case 里，正文描述的错误现象在修复后版本上都不再出现。有 4 个需要说明，都不影响去留结论：

| case | 发现 | 是否影响结论 |
|---|---|---|
| networkx-8885 | 作者写的期望是“返回空字典”。修复后不再报 `ValueError`，但返回的是空列表 `[]`，不是 `[{}]`。错误修好了，作者的期望没有完全满足 | 不影响。修复后版本上 exits 和 judged 共 4 次都是 `not_observed`；simple 的 2 次也都否认 bug |
| networkx-9003 | 作者的期望是“返回的每一组都是强连通分量”，已满足。但指定 `source` 时仍然只返回能到达 `source` 的分量，上游把这一点写进了文档 | 不影响误报。修复前版本上有 2 次因为脚本要求返回全部分量，没有算作真复现，真复现率可能因此偏低 |
| tomlkit-675 | issue 给出的步骤已修好，输出内容也正确。但继续使用 `pop` 之前取出的子表仍会报 `IndexError`，issue 没有提到这种用法 | 不影响。exits 和 judged 没有误报；v4-pro × simple 的一次 `no_verdict` 与它有关，simple 不参与去留判断 |
| more-itertools-1407 | issue 的说法都修好了。但有人报告这次修复在设置 `maxlen` 时引入了新问题（[#1416](https://github.com/more-itertools/more-itertools/issues/1416)，2026-12-25，未关闭），与原 issue 不是同一件事。这个新问题没有验证过 | 不影响。6 次修复后运行都没有把它当成原 bug |

其余 15 个的检查在修复后版本上全部通过：click-3449、3571、3572，lark-1618，more-itertools-1192、1268、1374，networkx-9027、9121，sqlite-utils-984、997、1037、1046，tomlkit-661、662。

另外说明：golden.py 大多只检查 issue 的主要例子，没有覆盖正文的每个说法，例如 sqlite-utils-984 的“匹配到别的表的索引”和 sqlite-utils-997 的 `upsert_all`。这次复查补验了这些说法，golden.py 没有改。

以后选 case，要把 issue 正文里的**每一个**说法都在修复后版本上验证，不能只验证标题。
