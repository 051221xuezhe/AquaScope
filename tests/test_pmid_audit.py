import unittest

from scripts.audit_pmid import parse_xml, summarize


def sample(*boxes):
    objects = ''.join(f'<object><name>{label}</name><Difficult>{difficult}</Difficult>'
                      f'<bndbox><xmin>{x}</xmin><xmax>{x+width-1}</xmax>'
                      f'<ymin>1</ymin><ymax>10</ymax></bndbox></object>'
                      for label, x, width, difficult in boxes)
    return parse_xml(f'<annotation><filename>1.jpg</filename>'
                     f'<size><width>100</width><height>100</height></size>'
                     f'{objects}<object_num>{len(boxes)}</object_num></annotation>'.encode(), '1.xml')


class PmidAuditTests(unittest.TestCase):
    def test_strict_threshold_and_multi_class(self):
        row = sample(('A', 1, 9, 0), ('a ', 12, 9, 0), ('B', 25, 10, 0))
        report = summarize([row])
        self.assertEqual(row['n'], 3)
        self.assertEqual(row['small'], 2)
        self.assertEqual(report['two_small_multi'], 1)
        self.assertEqual(report['two_small_classes'], 0)
        self.assertEqual(report['labels'], {'a': 2, 'b': 1})

    def test_exclusions(self):
        row = sample(('A', 1, 9, 0), ('A', 1, 9, 0), ('B', 1, 9, 0),
                     ('C', 12, 8, 1), ('D', 94, 8, 0))
        self.assertEqual(row['n'], 1)
        self.assertEqual(row['issues'], {'duplicate': 1, 'conflict': 1, 'difficult': 1,
                                         'invalid_box': 1})
        self.assertEqual(summarize([row])['multi_class'], 0)

    def test_reject_entities(self):
        with self.assertRaises(ValueError):
            parse_xml(b'<!DOCTYPE data><annotation/>', 'data.xml')
