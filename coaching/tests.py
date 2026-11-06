from django.test import SimpleTestCase

from .hosts import LOCAL_HOSTS, allowed_hosts


class AllowedHostsTests(SimpleTestCase):
    def test_default_is_this_computer_only(self):
        self.assertEqual(allowed_hosts(None, debug=True), LOCAL_HOSTS)
        self.assertEqual(allowed_hosts(" , ", debug=False), LOCAL_HOSTS)

    def test_private_lan_address_in_debug(self):
        self.assertEqual(allowed_hosts("192.168.1.23", debug=True), LOCAL_HOSTS + ["192.168.1.23"])
        self.assertIn("10.0.0.5", allowed_hosts("10.0.0.5, 172.16.4.2", debug=True))

    def test_rejects_public_names_and_production(self):
        for value in ["8.8.8.8", "example.com", "127.0.0.2", "*"]:
            with self.subTest(value=value), self.assertRaises(RuntimeError):
                allowed_hosts(value, debug=True)
        with self.assertRaises(RuntimeError):
            allowed_hosts("192.168.1.23", debug=False)
