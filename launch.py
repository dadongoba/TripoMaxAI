# -*- coding: utf-8 -*-
"""Run through Max Scripting > Run Script. Does not install startup scripts."""
import os
import sys

if sys.version_info < (3, 10):
    raise RuntimeError("TripoMaxAI requires 3ds Max 2024 / Python 3.10 or newer.")

root = os.path.dirname(os.path.abspath(__file__))
source = os.path.join(root, "src")
if source not in sys.path:
    sys.path.insert(0, source)

import tripo_max_ai
tripo_max_ai.register(data_root=os.path.join(root, "runtime"))
