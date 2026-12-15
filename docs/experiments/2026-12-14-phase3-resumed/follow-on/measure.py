"""The same accounting as the first 40, for the next three windows."""
import sys
from pathlib import Path
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent))
import measure
measure.D=D
measure.main()
