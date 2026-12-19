from unittest import mock

from django.test import TestCase
from rest_framework.test import APIClient

from .models import IPCSections, CommunityQuestions, CommunityAnswers


class ApiFlowTests(TestCase):
    """End-to-end checks for every endpoint the frontend calls (URLs exactly as the frontend writes them)."""

    def setUp(self):
        self.client = APIClient()

    # ---------- helpers ----------

    def register(self, username='asha', email='asha@example.com', password='Str0ng-pass!'):
        return self.client.post('/ipc/register', {'username': username, 'email': email, 'password': password}, format='json')

    def login(self, email='asha@example.com', password='Str0ng-pass!'):
        return self.client.post('/ipc/login', {'email': email, 'password': password}, format='json')

    def auth(self):
        self.register()
        token = self.login().data['token']
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token}')

    # ---------- IPC data ----------

    def test_ipc_sections_loaded_once_each(self):
        res = self.client.get('/ipc/getall')
        self.assertEqual(res.status_code, 200)
        numbers = [r['section_number'] for r in res.data]
        self.assertGreater(len(numbers), 400)
        self.assertEqual(len(numbers), len(set(numbers)))

    def test_search(self):
        res = self.client.post('/ipc/search', {'search': 'theft'}, format='json')
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data['ipcs'])
        self.assertIn('theft', res.data['aisearch'].lower())
        for key in ('questions', 'answers'):
            self.assertIn(key, res.data)

    # ---------- accounts ----------

    def test_register_and_login(self):
        res = self.register()
        self.assertEqual(res.status_code, 201)
        self.assertIn('token', res.data)

        self.assertEqual(self.register().status_code, 400)  # duplicate username
        self.assertEqual(self.register(username='other').status_code, 400)  # duplicate email
        self.assertEqual(self.register(username='weak', email='w@example.com', password='123').status_code, 400)

        res = self.login(email='ASHA@example.com')  # email is case-insensitive
        self.assertEqual(res.status_code, 200)
        self.assertIn('token', res.data)

        self.assertEqual(self.login(password='wrong').status_code, 400)
        self.assertEqual(self.login(email='nobody@example.com').status_code, 404)

    def test_write_endpoints_require_login(self):
        for url in ('/ipc/addQuestion', '/ipc/addAnswer', '/ipc/vote/', '/ipc/getUserQuestions',
                    '/ipc/getUserAnswers', '/ipc/deleteQuestion', '/ipc/deleteAnswer'):
            self.assertEqual(self.client.post(url, {}, format='json').status_code, 401, url)

    # ---------- community ----------

    def test_full_community_flow(self):
        self.auth()

        res = self.client.post('/ipc/addQuestion', {'title': 'Is a verbal agreement valid?', 'content': 'Details'}, format='json')
        self.assertEqual(res.status_code, 201)
        qid = CommunityQuestions.objects.get().id

        res = self.client.post('/ipc/getQuestions', {'page': 1, 'per_page': 9}, format='json')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['total_count'], 1)
        self.assertEqual(res.data['questions'][0]['user_id'], 'asha@example.com')

        res = self.client.post('/ipc/addAnswer', {'question_id': qid, 'content': 'Usually yes.', 'user_id': 'spoof@x.com'}, format='json')
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.data['user_id'], 'asha@example.com')  # author can't be spoofed
        aid = res.data['id']

        res = self.client.post(f'/ipc/question/{qid}/', {}, format='json')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(res.data['answers']), 1)

        # like -> switch to dislike -> dislike again removes the vote
        res = self.client.post('/ipc/vote/', {'item_type': 'question', 'item_id': qid, 'vote_type': 1}, format='json')
        self.assertEqual((res.data['likes'], res.data['dislikes'], res.data['vote']), (1, 0, 1))
        res = self.client.post('/ipc/vote/', {'item_type': 'question', 'item_id': qid, 'vote_type': 0}, format='json')
        self.assertEqual((res.data['likes'], res.data['dislikes'], res.data['vote']), (0, 1, 0))
        res = self.client.post('/ipc/vote/', {'item_type': 'question', 'item_id': qid, 'vote_type': 0}, format='json')
        self.assertEqual((res.data['likes'], res.data['dislikes'], res.data['vote']), (0, 0, -1))
        res = self.client.post('/ipc/vote/', {'item_type': 'answer', 'item_id': aid, 'vote_type': 1}, format='json')
        self.assertEqual(res.data['likes'], 1)

        res = self.client.post(f'/ipc/question/{qid}/', {}, format='json')
        self.assertEqual(res.data['answers'][0]['vote'], 1)  # per-user vote state is returned

        self.assertEqual(self.client.post('/ipc/getUserQuestions', {'page': 1}, format='json').data['total_count'], 1)
        res = self.client.post('/ipc/getUserAnswers', {'page': 1}, format='json')
        self.assertEqual(res.data['total_count'], 1)
        self.assertEqual(res.data['answers'][0]['question'], {'id': qid, 'title': 'Is a verbal agreement valid?'})

        # someone else cannot delete it
        other = APIClient()
        other.post('/ipc/register', {'username': 'ravi', 'email': 'ravi@example.com', 'password': 'An0ther-pass!'}, format='json')
        tok = other.post('/ipc/login', {'email': 'ravi@example.com', 'password': 'An0ther-pass!'}, format='json').data['token']
        other.credentials(HTTP_AUTHORIZATION=f'Token {tok}')
        self.assertEqual(other.post('/ipc/deleteQuestion', {'question_id': qid}, format='json').status_code, 404)

        self.assertEqual(self.client.post('/ipc/deleteAnswer', {'answer_id': aid}, format='json').status_code, 200)
        self.assertEqual(self.client.post('/ipc/deleteQuestion', {'question_id': qid}, format='json').status_code, 200)
        self.assertFalse(CommunityQuestions.objects.exists())
        self.assertFalse(CommunityAnswers.objects.exists())

    def test_missing_question_and_bad_page(self):
        self.assertEqual(self.client.post('/ipc/question/99999/', {}, format='json').status_code, 404)
        res = self.client.post('/ipc/getQuestions', {'page': 'abc'}, format='json')
        self.assertEqual(res.status_code, 200)

    # ---------- AI endpoints (LLM mocked) ----------

    def test_ai_chat(self):
        fake = mock.Mock(perform_conversational_chat=mock.Mock(return_value='IPC 460 explained'))
        with mock.patch('ipc.views._rag', return_value=fake):
            res = self.client.post('/ai-chat/', {'chat_history': [{'role': 'user', 'content': 'IPC 460?'}]}, format='json')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['response'], 'IPC 460 explained')
        self.assertEqual(self.client.post('/ai-chat/', {}, format='json').status_code, 400)

    def test_semantic_search(self):
        fake = mock.Mock(perform_rag_search=mock.Mock(return_value={'ai_answer': 'x', 'semantic_matches': []}))
        with mock.patch('ipc.views._rag', return_value=fake):
            res = self.client.post('/ipc/semantic-search/', {'query': 'theft'}, format='json')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['ai_answer'], 'x')

    def test_health(self):
        self.assertEqual(self.client.get('/').status_code, 200)
        res = self.client.get('/diagnostics/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['database'], 'healthy')
        self.assertTrue(res.data['faiss_index_exists'])
