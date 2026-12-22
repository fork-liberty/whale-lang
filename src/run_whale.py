#!/usr/bin/env python3
# Whale（鲸语）编译器入口
# 用法:
#   python run_whale.py examples/hello.whale            # 只生成 .ll
#   python run_whale.py examples/hello.whale --emit-ll  # 同时打印 IR
#   python run_whale.py examples/hello.whale --run      # 用 clang 编译并运行
#   python run_whale.py examples/hello.whale --no-opt   # 关闭优化
from whale.cli import main

if __name__ == '__main__':
    main()
