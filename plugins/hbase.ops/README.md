# hbase.ops：HBase 运维插件

提供 HBase 健康检查、`hbase-site.xml` 脱敏查看、表只读查询和 systemd 服务控制。所有实现均为 Bash，不包含自由 HBase shell 脚本入口。

> **适配声明**：HBase 1.2.6.1、Hadoop 3.3.6、ZooKeeper 3.9.3 是本插件的目标适配版本，不代表已在真实集群完成认证。版本命令输出原样展示，脚本不会仅因版本号不同而拒绝执行；上线前仍须在目标发行版、JDK、Kerberos 与 systemd 环境中验证。

## 工具

| 工具 | 功能 | 确认与风险 |
| --- | --- | --- |
| `hbase.ops.health` | HBase/Hadoop/ZooKeeper 版本，`jps -l` 中的 HMaster/RegionServer，以及 `hbase status` | 只读，`confirm.required=false`；任何检查失败都会返回非零 |
| `hbase.ops.config` | 输出 `hbase-site.xml`，敏感属性值统一替换为 `******` | 只读，`confirm.required=false` |
| `hbase.ops.table` | 固定 `list` / `describe` / `scan`；`scan` 默认 10 行，最大 100 行 | 只读，`confirm.required=false` |
| `hbase.ops.service` | `systemctl status/start/stop/restart`，角色为 `master` 或 `regionserver` | 工具级 `confirm.required=true`；停止或重启可能造成控制面或读写中断 |

`hbase.ops.service` 的确认是工具级静态配置，因此即使 `action=status` 也会经过确认；这不会改变 `status` 本身只读的事实。

## 依赖与路径解析

目标节点需要：

- Bash、AWK，以及可执行的 HBase 客户端；目标版本为 HBase 1.2.6.1。
- Hadoop 与 ZooKeeper 命令用于健康检查，目标版本分别为 3.3.6、3.9.3。
- JDK 的 `jps`，用于识别 `HMaster` 和 `RegionServer` JVM 进程。
- 服务控制要求 systemd/`systemctl`；变更操作通常需要 root 或已授权的 systemd 权限。

路径均通过参数或环境变量确定，不硬编码目标服务器：

- `hbase_home` → `HBASE_HOME` → `$HBASE_HOME/bin/hbase`；未设安装目录时从 `PATH` 查找。
- `hbase_bin`（或 `HBASE_BIN`）可直接指定 `hbase` 可执行文件，优先于安装目录。
- `hadoop_home` → `HADOOP_HOME` → `$HADOOP_HOME/bin/hadoop`，否则查找 `PATH`。
- `zookeeper_home` → `ZOOKEEPER_HOME` → `$ZOOKEEPER_HOME/bin/zkServer.sh`，否则查找 `PATH`。
- `java_home` → `JAVA_HOME` → `$JAVA_HOME/bin/jps`，否则查找 `PATH`。
- 配置路径优先使用 `config_file`；否则使用 `HBASE_CONF_DIR/hbase-site.xml`，再否则使用 `hbase_home/HBASE_HOME` 下的 `conf/hbase-site.xml`。

服务名默认是 `hbase-master` 与 `hbase-regionserver`，可分别通过 `master_service`、`regionserver_service` 修改。服务名仅允许字母、数字、点、下划线、`@`、连字符，且必须以字母或数字开头。服务工具也接受安装路径参数并导出对应环境变量，但**不会改写 unit 文件**；unit 内的 `ExecStart`、用户、环境与服务依赖仍由管理员配置。

## 使用示例

```bash
# 健康检查；路径也可由同名大写环境变量提供
./bin/opsctl.exe run tool hbase.ops.health \
  --set hbase_home=/opt/hbase \
  --set hadoop_home=/opt/hadoop \
  --set zookeeper_home=/opt/zookeeper \
  --set java_home=/usr/lib/jvm/java --no-prompt

# 直接指定 hbase 命令
./bin/opsctl.exe run tool hbase.ops.table \
  --set action=list --set hbase_bin=/opt/hbase/bin/hbase --no-prompt

# 查看默认 hbase-site.xml，敏感值会脱敏
./bin/opsctl.exe run tool hbase.ops.config --set hbase_home=/opt/hbase --no-prompt

# 查看表结构与有限行 scan
./bin/opsctl.exe run tool hbase.ops.table --set action=describe --set table=default:events --no-prompt
./bin/opsctl.exe run tool hbase.ops.table --set action=scan --set table=default:events --set limit=20 --no-prompt

# 查看服务；工具级确认仍会触发
./bin/opsctl.exe run tool hbase.ops.service --set action=status --set role=master

# 使用自定义 unit 名重启 RegionServer（高风险，先核对变更窗口）
./bin/opsctl.exe run tool hbase.ops.service \
  --set action=restart --set role=regionserver \
  --set regionserver_service=hbase-regionserver.service
```

Windows 示例中的 `./bin/opsctl.exe` 只是仓库统一 CLI 写法；Bash 脚本实际需要在具有上述依赖的 Linux/Unix 目标环境运行。

## HBase shell 与 scan 限制

HBase shell 输入只由固定 action 映射生成：

| action | 生成的命令 |
| --- | --- |
| `status`（健康工具内部） | `status` |
| `list` | `list` |
| `describe` | `describe '<表名>'` |
| `scan` | `scan '<表名>', {LIMIT => <1..100>}` |

表名只允许字母、数字、点、下划线、冒号和连字符，防止把额外 shell 语句拼入输入。`scan` 的 `LIMIT` 是 HBase 返回行数上限，不是终端文本行数；小于 1、大于 100、非整数都会在启动 HBase 前被拒绝。

## 配置脱敏

属性 `name` 包含以下任意片段（不区分大小写）时，其 `value` 被替换为 `******`：

- `password`
- `secret`
- `token`
- `keytab`

例如 Kerberos keytab 路径也属于敏感值，不会原样输出。普通属性保持原文。脱敏基于 `hbase-site.xml` 的 property/name/value 结构；非标准 XML、被拆分异常的标签或新型敏感属性命名应先人工复核，不能把它当作通用秘密扫描器。

## 退出行为

- 成功完成所有请求时退出码为 `0`。
- 参数非法、缺表名、`scan` 超限、服务名非法、命令缺失、配置不可读均在执行对应操作前以非零退出。
- 健康检查会尽量跑完所有检查项；Hadoop/ZooKeeper/JPS 不可用、缺少 HMaster 或 RegionServer、`hbase status` 失败都会使最终退出码非零。
- 表查询保留 `hbase shell -n` 的非零退出码；服务工具保留 `systemctl` 的非零退出码。`systemctl status` 对未运行或不存在的服务返回非零也会原样传播。
- 服务变更由 opsctl 在启动脚本前确认；脚本内部不再提供交互式确认，也不会用自动回答绕过确认。

## 离线测试

测试通过 fake HBase/Hadoop/ZooKeeper/JPS/systemctl 命令记录参数与 stdin，不连接真实集群：

```bash
bash -n plugins/hbase.ops/scripts/*.sh
python3 -m unittest discover -s plugins/hbase.ops/tests -v
```

覆盖版本输出、路径与参数解析、固定命令拼装、敏感配置脱敏、失败退出码传播和 scan 上限。生产使用前仍需在隔离的真实测试集群补充认证、权限、多 RegionServer 与实际故障场景验证。
