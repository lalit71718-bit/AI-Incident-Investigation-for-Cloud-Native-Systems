import unittest

import payment


class Charge(unittest.TestCase):
    def test_a_card_is_charged(self):
        self.assertEqual(payment.charge("card:hdfc", 499), {"status": "charged", "receipt": "Paid Rs 499.00 by card, HDFC Bank"})

    def test_cash_is_paid_at_the_door(self):
        self.assertEqual(payment.charge("cod", 499)["status"], "to pay")

    def test_a_declined_card_is_refused(self):
        with self.assertRaises(payment.Declined):
            payment.charge("declined", 499)


if __name__ == "__main__":
    unittest.main()
