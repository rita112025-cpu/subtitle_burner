#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""執行入口：python run.py 或 launch.bat"""

import os
import sys

# 確保上層目錄在 sys.path，讓 subtitle_burner 套件可被匯入
_parent = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _parent not in sys.path:
    sys.path.insert(0, _parent)

from subtitle_burner.app import main

if __name__ == "__main__":
    main()
