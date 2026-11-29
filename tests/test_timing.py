import unittest
from sensor import NORMAL, timing, short_exposure, SENSOR_ID


class TimingTests(unittest.TestCase):
    def test_known_values(self):
        self.assertEqual(SENSOR_ID, bytes.fromhex("00bf"))
        self.assertEqual(timing()[0x31CA], 0x010A)
        self.assertEqual(timing()[0x31D2], 0x0109)
        self.assertEqual(timing()[0x31CC], 0x00F3)

    def test_restore(self):
        bank = NORMAL.copy()
        with short_exposure(bank.__getitem__, bank.__setitem__):
            self.assertEqual(bank, timing())
        self.assertEqual(bank, NORMAL)

    def test_restore_on_exception(self):
        bank = NORMAL.copy()
        with self.assertRaisesRegex(ValueError,"test"):
            with short_exposure(bank.__getitem__, bank.__setitem__):
                raise ValueError("test")
        self.assertEqual(bank, NORMAL)

    def test_restore_on_partial_write(self):
        bank = NORMAL.copy()
        def write(address, value):
            bank[address] = value
            if address == 0x31D2 and value != NORMAL[address]:
                raise IOError("test write failure")
        with self.assertRaises(IOError):
            with short_exposure(bank.__getitem__,write):
                self.fail("Unexpected success")
        self.assertEqual(bank,NORMAL)

    def test_reject_unknown_bank(self):
        bank = NORMAL.copy()
        bank[0x31CA] = 2
        old = bank.copy()
        with self.assertRaises(RuntimeError):
            with short_exposure(bank.__getitem__,bank.__setitem__):
                self.fail("Unexpected write")
        self.assertEqual(bank,old)



if __name__ == "__main__":
    unittest.main()
