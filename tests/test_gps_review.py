import json
import os
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from fastapi import HTTPException
from api import vsf_routes as api


class GPSReviewTests(unittest.TestCase):
    def setUp(self):
        self.key = "a"*64
        self.request = SimpleNamespace(url=SimpleNamespace(hostname="discovery.vanspotfinder.com"),
            headers={"origin":"https://discovery.vanspotfinder.com","sec-fetch-site":"same-origin",
                     "x-forwarded-proto":"https","x-vsf-review":"gps"})
        self.info = dict(groupe=234, gps_key=self.key, spot=149841)
        self.body = api.GPSReview(group=234, key=self.key, decision="accept")
        for context in (patch.dict(os.environ, DISCOVERY_READONLY="1"),
                        patch.object(api.discovery,"enabled",return_value=True),
                        patch.object(api.discovery,"gps_reviews",return_value=()),
                        patch.object(api,"REVIEW")):
            context.start()
            self.addCleanup(context.stop)

    @patch.object(api,"_review")
    def test_version_exposes_only_snapshot_and_gps_revision(self, view):
        version = dict(date="2027-01-01T10:00:00Z",gps_version="d")
        view.return_value={"meta":dict(version,private=True),"groups":[{"info":self.info}]}
        response = api.local_review("version")
        self.assertEqual(json.loads(response.body),version)
        self.assertEqual(response.headers["cache-control"],"no-store")

    @patch.object(api.discovery,"save_gps_review")
    @patch.object(api,"_review")
    def test_only_pending_source_and_matching_previous_choice(self, view, save):
        view.return_value={"groups":[{"info":self.info}]}
        self.assertTrue(api.review_gps(self.request,self.body)["ok"])
        save.assert_called_once_with(self.key,234,149841,"accept",None)
        self.assertEqual(view.call_args.args[-1],((self.key,"accept"),))
        self.info.update(gps_resolution="reject",gps_previous=149841,spot=None)
        with self.assertRaises(HTTPException) as error:
            api.review_gps(self.request,self.body)
        self.assertEqual(error.exception.status_code,409)
        self.assertEqual(save.call_count,1)
        api.discovery.gps_reviews.return_value=((self.key,"reject"),)
        api.review_gps(self.request,api.GPSReview(group=234,key=self.key,decision="undo",previous="reject"))
        save.assert_called_with(self.key,234,149841,"undo","reject")

    @patch.object(api.discovery,"save_gps_review")
    @patch.object(api,"_review")
    def test_no_write_on_other_origin_stale_target_or_failed_recompute(self, view, save):
        with patch.dict(self.request.headers,origin="https://example.org"):
            with self.assertRaises(HTTPException) as error:
                api.review_gps(self.request,self.body)
            self.assertEqual(error.exception.status_code,403)
        view.return_value={"groups":[]}
        with self.assertRaises(HTTPException) as error:
            api.review_gps(self.request,self.body)
        self.assertEqual(error.exception.status_code,409)
        view.side_effect=[{"groups":[{"info":self.info}]},HTTPException(503)]
        with self.assertRaises(HTTPException) as error:
            api.review_gps(self.request,self.body)
        self.assertEqual(error.exception.status_code,503)
        save.assert_not_called()
