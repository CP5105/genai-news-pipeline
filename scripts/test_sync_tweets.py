import os
import unittest
from unittest.mock import patch

import sync_tweets as sync


@patch.dict(os.environ, {"X_METRICS_PROVIDER": "blipbird", "BLIPBIRD_API_KEY": "metrics"})
@patch.object(sync, "TWITTER_API_KEY", "legacy")
@patch.object(sync, "MongoClient")
@patch.object(sync.requests, "get")
class EngagementRefreshTests(unittest.TestCase):
    @patch.object(sync.time, "sleep")
    @patch.object(sync, "UpdateOne")
    def test_updates_only_returned_requested_ids(self, update, sleep, get, mongo):
        collection = mongo.return_value[sync.MONGO_DATABASE]["articles"]
        collection.find.return_value = [{"_id": "10"}, {"_id": "11"}]
        get.return_value.status_code = 200
        get.return_value.json.return_value = {
            "tweets": [{"id": "11", "likeCount": 7}, {"id": "99"}]
        }

        sync.update_tweets("articles")

        get.assert_called_once_with(
            "https://api.blipbird.com/twitter/tweets",
            headers={"X-API-Key": "metrics"},
            params={"tweet_ids": "10,11"},
            timeout=20,
            allow_redirects=False,
        )
        update.assert_called_once()
        selector, changes = update.call_args.args
        self.assertEqual(selector, {"_id": "11"})
        self.assertEqual(changes["$set"]["engagement"]["like_count"], 7)
        self.assertFalse(changes["$set"]["needs_update"])
        collection.bulk_write.assert_called_once_with([update.return_value])

    def test_missing_key_fails_before_opening_database(self, get, mongo):
        os.environ["BLIPBIRD_API_KEY"] = ""
        with self.assertRaisesRegex(ValueError, "blipbird"):
            sync.update_tweets("articles")
        mongo.assert_not_called()
        get.assert_not_called()

    def test_legacy_shutdown_stops_before_second_batch(self, get, mongo):
        del os.environ["X_METRICS_PROVIDER"]
        collection = mongo.return_value[sync.MONGO_DATABASE]["articles"]
        collection.find.return_value = [{"_id": str(i)} for i in range(6)]
        get.return_value.status_code = 410

        sync.update_tweets("articles")

        get.assert_called_once()
        self.assertEqual(get.call_args.args[0], "https://api.twitterapi.io/twitter/tweets")
        self.assertEqual(get.call_args.kwargs["headers"]["X-API-Key"], "legacy")
        collection.bulk_write.assert_not_called()
        mongo.return_value.close.assert_called_once()
