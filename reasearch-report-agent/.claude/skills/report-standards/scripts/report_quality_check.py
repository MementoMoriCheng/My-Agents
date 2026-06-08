"""
向后兼容入口 — 实际校验逻辑已迁移到 delivery_checks.py。

新代码请直接调用 delivery_checks.py；本文件保留以免旧脚本/文档链接失效。
"""

from delivery_checks import main

if __name__ == "__main__":
    main()
