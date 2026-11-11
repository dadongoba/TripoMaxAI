"""Run the packaged Studio worker from the local project."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from tripo_max_ai.studio_worker import main
if __name__=="__main__":main()
