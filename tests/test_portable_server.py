from http.client import HTTPConnection
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

from moc_portable_server import MAX_BYTES, create_server


class LocalTeachingTests(unittest.TestCase):
    def setUp(self):
        self.temp=self.enterContext(TemporaryDirectory())
        self.enterContext(patch.dict("os.environ",ANPM_TEACHING_SERVER_TOKEN="test-only-inbound-secret",ANPM_TEACHER_API_KEY=""))
        self.server=create_server(self.temp,port=0)
        self.thread=Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.addCleanup(self.close)

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def request(self,method,path,data=None,**headers):
        head={"Content-Type":"application/json","Authorization":"Bearer test-only-inbound-secret",**headers}
        body=data if isinstance(data,bytes) else None if data is None else json.dumps(data)
        c=HTTPConnection("127.0.0.1",self.server.server_port,timeout=4)
        try:
            c.request(method,path,body=body,headers=head)
            r=c.getresponse()
            raw=r.read()
            self.assertNotIn(b"test-only-inbound-secret",raw)
            return r.status,json.loads(raw)
        finally:
            c.close()

    def test_teaches_once_through_real_verifier_and_asks_with_zero_teacher_calls(self):
        self.assertEqual(self.request("GET","/v1/describe")[1]["generation"],0)
        proposal={"implementation":"def extend(unit_price_cents, quantity):\n    return unit_price_cents * quantity"}
        receipt={"id":"external-1","teacher_identity":{"adapter":"script","model":"study-model"},
                 "finish_reason":"eos","usage":{"kind":"unavailable","input":None,"output":None,"total":None}}
        data={"proposal":proposal,"receipt":receipt,"expected_generation":0,"capability":"line_subtotal","lesson_id":"local-1"}
        with patch("moc_connected_teacher.request_teacher",side_effect=AssertionError("inbound code called a teacher")):
            status,result=self.request("POST","/v1/lessons",data)
            self.assertEqual((status,result["status"],result["receipt_origin"]),(200,"admitted","client_asserted"))
            self.assertEqual(self.request("POST","/v1/lessons",data)[1],result)
            self.assertEqual(self.request("GET","/v1/lessons/local-1")[1]["status"],"admitted")
            self.assertEqual(self.request("GET","/v1/describe")[1]["generation"],1)
            self.assertEqual(self.request("GET","/v1/lessons/never")[0],404)
            answer=self.request("POST","/v1/ask",{"prompt":"What do these goods cost?"})[1]
            self.assertEqual((answer["status"],answer["teacher_calls"]),("deferred",0))

    def test_wrong_origins_hosts_credentials_methods_and_bodies_cannot_stage(self):
        for extra,status in (({"Origin":"https://foreign.invalid"},403),({"Host":"foreign.invalid"},403),
                             ({"Authorization":"Bearer wrong"},401),({"Sec-Fetch-Site":"cross-site"},403),
                             ({"Content-Type":"text/plain"},415)):
            self.assertEqual(self.request("POST","/v1/ask",{"prompt":"x"},**extra)[0],status)
        self.assertEqual(self.request("POST","/v1/ask",b'{"prompt":"x","prompt":"other"}')[0],400)
        self.assertEqual(self.request("POST","/v1/ask",b" "* (MAX_BYTES+1))[0],413)
        self.assertEqual(self.request("POST","/v1/ask",{"prompt":"test-only-inbound-secret"})[0],400)
        self.assertEqual(self.request("GET","/v1/lessons/../bad")[0],400)
        self.assertEqual(self.request("GET","/v1/describe")[1]["generation"],0)
        with self.assertRaisesRegex(ValueError,"loopback"):
            create_server(self.temp,host="0.0.0.0",port=0)
