@todo
Feature: Sign-up, login and logout
  TO BE BUILT. Guests must sign in before using the question page.

  Scenario Outline: Username length and character rules on sign-up
    When I sign up with username "<username>" and a password of 15 characters
    Then <outcome>

    Examples:
      | username | outcome                                                                                      |
      | ab       | I see the message "Username must contain 3-32 characters." and I am not logged in              |
      | abc      | sign-up succeeds                                                                             |
      | aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa | sign-up succeeds                                                                   |
      | aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa | I see the message "Username must contain 3-32 characters." and I am not logged in |
      | film fan | I see the message "Username may only contain letters, digits and _." and I am not logged in |

  Scenario Outline: Password length rules on sign-up
    When I sign up with username "newuser99" and a password of <password_length> characters
    Then <outcome>

    Examples:
      | password_length | outcome                                                                             |
      | 14              | I see the message "Password must contain 15-128 characters." and I am not logged in |
      | 15              | sign-up succeeds                                                                    |
      | 128             | sign-up succeeds                                                                    |
      | 129             | I see the message "Password must contain 15-128 characters." and I am not logged in |

  Scenario: Login rejects a wrong password
    Given an account exists for username "filmfan_01" with the chosen password
    When I log in with username "filmfan_01" and password "wrong_password_value"
    Then I see the message "Invalid username or password."
    And I am not logged in

  Scenario: Guest cannot open the question page
    Given I am not logged in
    When I open the question page
    Then I see the login page
    And the question form is not shown