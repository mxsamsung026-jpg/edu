"""reservations 앱의 테스트 ID와 매핑(notes/FEATURE_MAP.md)이 맞는지 검사한다."""

from django.test import SimpleTestCase

from catalog.tests import ids


class ReservationTestIds(SimpleTestCase):
    def test_ids_match_feature_map(self):
        found = ids.problems("reservations")

        self.assertEqual(found, [], "\n" + "\n".join(found))
