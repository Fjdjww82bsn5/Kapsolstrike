# Capsule Strike - Python port (Panda3D)
# Runs on desktop (keyboard + mouse) and on Android (touch controls).
import sys

from panda3d.core import loadPrcFileData

if sys.platform == 'android' or hasattr(sys, 'getandroidapilevel'):
    loadPrcFileData('', '''
load-display pandagles2
audio-library-name null
sync-video true
notify-level warning
''')

from capsule_strike.game import CapsuleStrike

if __name__ == '__main__':
    CapsuleStrike().run()
