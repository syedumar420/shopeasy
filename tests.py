from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Order, Product


class StoreFlowTests(TestCase):
    def setUp(self):
        self.product = Product.objects.create(name="Test Mug", description="A mug", price="250.00", stock=3)
        self.sold_out = Product.objects.create(name="Empty Shelf", description="None", price="10.00", stock=0)
        self.user = User.objects.create_user("asha", "asha@example.com", "StrongPass123!")

    def test_listing_and_search(self):
        response = self.client.get(reverse("store:product_list"))
        self.assertContains(response, "Test Mug")
        response = self.client.get(reverse("store:product_list"), {"q": "mug"})
        self.assertContains(response, "Test Mug")
        self.assertNotContains(response, "Empty Shelf")

    def test_product_detail_page(self):
        response = self.client.get(self.product.get_absolute_url())
        self.assertContains(response, "A mug")

    def test_cart_add_update_remove(self):
        self.client.post(reverse("store:cart_add", args=[self.product.pk]), {"quantity": 2})
        self.assertEqual(self.client.session["cart"], {str(self.product.pk): 2})
        self.client.post(reverse("store:cart_update", args=[self.product.pk]), {"quantity": 10})
        self.assertEqual(self.client.session["cart"], {str(self.product.pk): 3})  # capped at stock
        self.client.post(reverse("store:cart_remove", args=[self.product.pk]))
        self.assertEqual(self.client.session["cart"], {})

    def test_ajax_add_returns_json(self):
        response = self.client.post(
            reverse("store:cart_add", args=[self.product.pk]),
            {"quantity": 1}, HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.json(), {"ok": True, "message": "Added Test Mug to your cart.", "count": 1})

    def test_out_of_stock_cannot_be_added(self):
        response = self.client.post(
            reverse("store:cart_add", args=[self.sold_out.pk]), HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertFalse(response.json()["ok"])

    def test_checkout_requires_login(self):
        response = self.client.get(reverse("store:checkout"))
        self.assertRedirects(response, f"{reverse('store:login')}?next={reverse('store:checkout')}")

    def test_registration_and_order_processing(self):
        self.client.post(reverse("store:register"), {
            "username": "ravi", "email": "ravi@example.com",
            "password1": "AnotherPass456!", "password2": "AnotherPass456!",
        })
        self.assertTrue(User.objects.filter(username="ravi").exists())

        self.client.post(reverse("store:cart_add", args=[self.product.pk]), {"quantity": 2})
        response = self.client.post(reverse("store:checkout"), {
            "full_name": "Ravi Kumar", "phone": "9999999999", "address": "12 MG Road",
        })
        order = Order.objects.get()
        self.assertRedirects(response, reverse("store:order_detail", args=[order.pk]))
        self.assertEqual(order.total, 500)
        self.assertEqual(order.items.get().quantity, 2)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 1)
        self.assertEqual(self.client.session["cart"], {})
        self.assertContains(self.client.get(reverse("store:order_detail", args=[order.pk])), "Order placed")

    def test_cannot_view_someone_elses_order(self):
        order = Order.objects.create(user=self.user, full_name="A", address="B", phone="C", total=0)
        self.client.force_login(User.objects.create_user("other", password="x"))
        self.assertEqual(self.client.get(reverse("store:order_detail", args=[order.pk])).status_code, 404)

    def test_checkout_fails_when_stock_is_short(self):
        self.client.force_login(self.user)
        self.client.post(reverse("store:cart_add", args=[self.product.pk]), {"quantity": 3})
        self.product.stock = 1
        self.product.save()
        self.client.post(reverse("store:checkout"), {"full_name": "A", "phone": "1", "address": "B"})
        self.assertEqual(Order.objects.count(), 0)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 1)

    def test_logout_is_post_only(self):
        self.client.force_login(self.user)
        self.client.post(reverse("store:logout"))
        self.assertNotIn("_auth_user_id", self.client.session)
