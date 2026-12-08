import unittest
from copy import deepcopy
from ml.accuracy import analyze, sweep, mine, release
from ml.recordings import reconstruct, audit, assign
from ml.replay_research import replay
from classpulse.intelligence import RoleIntelligenceConfig


def fixture():
    frames=[]
    for t in range(4):
        frames.append(dict(id=str(t),recording='r',timestamp=t,width=100,height=100,
            reviewed=True,teacher_boxes=[[10,10,40,40]],teacher_predictions=[dict(box=[10,10,40,40],confidence=.9)],
            person_predictions=[],verifier_predictions=[],conditions=['adult_classroom']))
    return dict(version='fixture',split='validation',frames=frames,duration=10,period=1)


class ResearchTests(unittest.TestCase):
    def test_detection_and_calibration(self):
        data=fixture()
        data['frames'][0]['teacher_predictions'].append(dict(box=[60,60,80,80],confidence=.8))
        result=analyze(data)
        self.assertEqual(result['detection'],dict(tp=4,fp=1,fn=0,precision=.8,recall=1.0,f1=8/9))
        self.assertEqual(result['calibration']['count'],5)
        self.assertEqual(result['role_coverage'],0)

    def test_absence_review_and_test_split(self):
        data=fixture()
        data['frames'][0]['teacher_boxes']=[]
        with self.assertRaises(ValueError): analyze(data)
        data['frames'][0]['verified_absent']=True
        analyze(data)
        data['split']='test'
        with self.assertRaises(ValueError): sweep(data,dict(confidence=[.6],nms=[.6],min_recall=.8,max_negative_frame_fp=0))

    def test_review_queue_and_release(self):
        data=fixture();data['split']='train'
        data['frames'][0]['teacher_predictions'].append(dict(box=[60,60,80,80],confidence=.9))
        queue=mine(data,analyze(data));self.assertEqual(len(queue),1)
        queue[0].update(decision='accept',reason='reviewed false positive')
        self.assertEqual(len(release(data,queue,'new')['accepted']),1)
        queue[0]['frame_digest']='bad'
        with self.assertRaises(ValueError): release(data,queue,'new')

    def test_recording_group_checks(self):
        self.assertEqual(reconstruct('lecture_frame_42'),('lecture',42))
        rows=[dict(original='a',split='train',recording='r',classroom='c',frame_index=1,sha256='a',status='verified'),dict(original='b',split='val',recording='r',classroom='c',frame_index=2,sha256='b',status='verified')]
        self.assertTrue(any(f['kind']=='near_adjacent' for f in audit(rows)['findings']))
        self.assertEqual(assign(rows,'42')[0]['split'],assign(rows,'42')[1]['split'])

    def test_replay_variants(self):
        data=fixture()
        variants=[dict(tracking=t,context=c,person=p,verifier=v) for t,c,p,v in [(False,False,False,False),(True,True,False,False),(True,False,True,True)]]
        for variant in variants:
            result=replay(deepcopy(data),variant)
            self.assertIn('unknown_seconds',result)

    def test_temporal_role_profile_runs_through_cached_replay(self):
        data=fixture()
        variant=dict(tracking=True,context=True,person=False,verifier=False)
        baseline=replay(deepcopy(data),variant)
        temporal=replay(deepcopy(data),variant,role_profile=RoleIntelligenceConfig(mode='temporal'))
        spatial=replay(deepcopy(data),variant,role_profile=RoleIntelligenceConfig(mode='temporal_spatial'))
        self.assertEqual((baseline['role_profile'],temporal['role_profile'],spatial['role_profile']),
                         ('baseline','temporal','temporal_spatial'))
        self.assertEqual(temporal['unknown_seconds'],baseline['unknown_seconds'])
        self.assertEqual(spatial['unknown_seconds'],baseline['unknown_seconds'])
        self.assertEqual(temporal['frames'],baseline['frames'])
        self.assertEqual(spatial['frames'],baseline['frames'])
        normalize=lambda rows:[{key:value for key,value in row.items() if key!='evidence_event'} for row in rows]
        self.assertEqual(normalize(temporal['reports']),normalize(baseline['reports']))
        self.assertEqual(normalize(spatial['reports']),normalize(baseline['reports']))

if __name__=='__main__': unittest.main()
