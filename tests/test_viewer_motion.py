"""Unit tests for 3D viewer motion catalog and clip resolution."""
import unittest

from studio.core.viewer_motion import featured_motion


def clip(file, duration, name=None, loop=False):
    return dict(file=file, name=name or file, duration=duration, bytes=100, downloaded=True, loop=loop)


class ViewerMotionTest(unittest.TestCase):
    def test_opening_hands_off_at_controller_exit(self):
        clips = [clip('intro', 11.5333), clip('idle', 2.5), clip('fromWeapon', 1)]
        states = {
            'Overview.FromOveview': dict(clip='intro', exit=dict(to='Overview.Idle', at=10.7147, fade=.8628)),
            'Overview.FromWeapon': dict(clip='fromWeapon', exit=dict(to='Overview.Idle', at=.9)),
            'Overview.Idle': dict(clip='idle'),
        }
        programs, groups = featured_motion(clips, {'states': states}, {}, {})
        overview = programs['@overview']
        self.assertTrue(overview['loopTail'])
        self.assertEqual([p['file'] for p in overview['parts']], ['intro', 'idle'])
        self.assertEqual(overview['parts'][1]['at'], 10.7147)
        self.assertEqual(overview['parts'][1]['fade'], .8628)
        self.assertEqual(overview['routes']['weapon'][0]['file'], 'fromWeapon')
        self.assertEqual(groups[0]['items'][0]['bytes'], 200)

    def test_combat_keeps_camera_and_voice_in_source_time(self):
        clips = [clip('first', 3), clip('finish', 2)]
        shot = {'at': .1, 'duration': 1, 'rate': 60, 'frames': [0]*8}
        voice = {'time': .3}
        move = {'id': 'ultimate', 'key': 'ultimate_skill', 'parts': [
            dict(clip='first', at=0, offset=.1, speed=1, length=2.7, events={'camera': [shot], 'sounds': [voice]}),
            dict(clip='finish', at=2.7, offset=.2, speed=.5, length=3.6),
        ]}
        programs, _ = featured_motion(clips, {}, {'rows': [move]}, {})
        parts = programs['@ultimate_skill']['parts']
        self.assertEqual(parts[0]['camera'], [shot])
        self.assertEqual(parts[0]['sounds'], [voice])
        self.assertEqual((parts[1]['at'], parts[1]['offset'], parts[1]['speed']), (2.7, .2, .5))
