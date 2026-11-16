import sys
from pathlib import Path

# Cho phép `import tsspike` và `import measure` khi chạy pytest từ bất kỳ thư mục nào.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
